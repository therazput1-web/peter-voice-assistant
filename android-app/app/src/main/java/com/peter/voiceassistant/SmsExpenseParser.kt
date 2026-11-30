package com.peter.voiceassistant

/**
 * Bank-SMS expense parser for the APK (v3.7.0, B6/B8).
 *
 * A Kotlin mirror of `peter/sms_expenses.py` (v3.6.0 A10) — the same
 * sender allowlist, the same extraction rules, the same hard rules:
 *
 * 1. **Only financial senders.** The sender ID must match a known
 *    Indian bank / UPI-app pattern. Personal senders are rejected
 *    outright — Peter never parses a chat message.
 * 2. **Never OTPs.** Any body containing "OTP" is rejected outright,
 *    before anything else is looked at.
 * 3. **Never log the body.** The parser takes the body, returns the
 *    extracted fields, and never writes it anywhere. The result
 *    contains amount, merchant, account-last-4, type and a suggested
 *    category — never the full text.
 * 4. **Pending only.** The result is a *pending* expense: it must be
 *    approved on the review screen before it ever enters
 *    `expenses.json`. Nothing here saves anything.
 *
 * Pure Kotlin, no Android classes — unit-testable on the JVM, and
 * the JVM tests run the same fixtures as the Python suite so the two
 * implementations cannot drift silently.
 */
object SmsExpenseParser {

    val BANK_SENDER_PATTERNS = listOf(
        "HDFCBK", "SBIBNK", "SBIINB", "ICICIB", "AXISBK", "KOTAKB",
        "YESBNK", "PNB", "BOB", "IDFCFB", "FEDERAL", "INDUSBK",
        "UNIONB", "CANBNK", "BOI", "CENTRLBK", "IOB", "UCOBNK",
        "GPAYIN", "GOOGLEPAY", "PHONPE", "PHONEPE", "PAYTMB", "PAYTM",
        "BHIMUPI", "AMAZONP", "WHATSAPP"
    )

    private val AMOUNT_RE =
        Regex("""(?:Rs\.?|INR)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)""", RegexOption.IGNORE_CASE)
    private val ACCOUNT_RE =
        Regex("""(?:A/c|Acct|Account)(?:\s+No\.?)?\s*(?:XX|\*|x)*\s*(\d{4})""", RegexOption.IGNORE_CASE)
    private val OTP_RE = Regex("""\botp\b""", RegexOption.IGNORE_CASE)
    private val SENDER_PREFIX_RE = Regex("""^(?:AD|BP|VM|JM|VK|DM|TM)-""", RegexOption.IGNORE_CASE)

    private val DEBIT_WORDS =
        listOf("debited", "debit", "paid", "sent", "spent", "withdrawn", "deducted")
    private val CREDIT_WORDS =
        listOf("credited", "credit", "received", "deposited", "refund")

    private val CATEGORY_KEYWORDS: List<Pair<String, List<String>>> = listOf(
        // Order matters: "metro card recharge" is a recharge, not a
        // trip, so Recharge is checked before Transport.
        "Food" to listOf("swiggy", "zomato", "dominos", "pizza", "kfc", "mcdonald",
            "restaurant", "cafe", "food", "blinkit", "zepto", "dunzo"),
        "Recharge" to listOf("recharge", "jio", "airtel", "vi ", "vodafone", "bsnl"),
        "Transport" to listOf("uber", "ola", "rapido", "metro", "irctc", "petrol",
            "fuel", "fastag", "parking"),
        "Shopping" to listOf("amazon", "flipkart", "myntra", "ajio", "meesho",
            "bigbasket", "dmart", "kirana"),
        "Entertainment" to listOf("netflix", "spotify", "hotstar", "prime video",
            "bookmyshow", "youtube", "pvr", "cinema"),
        "Utilities" to listOf("electricity", "bescom", "tata power", "water bill",
            "broadband", "gas"),
        "Health" to listOf("hospital", "pharmacy", "apollo", "medplus", "doctor",
            "clinic"),
        "Education" to listOf("school", "college", "university", "fees", "course",
            "tuition")
    )

    private val TRAILING_WORDS =
        setOf("ride", "purchase", "payment", "booking", "fee", "consultation", "bill", "for")

    /** A parsed bank SMS, waiting for the user's approval. */
    data class PendingExpense(
        val pending: Boolean = true,
        val type: String, // "debit" or "credit"
        val amount: Double,
        val merchant: String?,
        val accountLast4: String?,
        val category: String,
        val sender: String,
        val date: Long
    )

    fun normaliseSender(sender: String): String =
        SENDER_PREFIX_RE.replace(sender.trim().uppercase(), "")

    fun isBankSender(sender: String): Boolean {
        val normalised = normaliseSender(sender)
        return BANK_SENDER_PATTERNS.any { it in normalised }
    }

    /** Why this SMS must not be parsed (null = it may be parsed). */
    fun rejectionReason(sender: String, body: String): String? {
        if (OTP_RE.containsMatchIn(body)) return "otp"
        if (!isBankSender(sender)) return "not-a-bank-sender"
        if (!AMOUNT_RE.containsMatchIn(body)) return "no-amount"
        val low = body.lowercase()
        if ((DEBIT_WORDS + CREDIT_WORDS + listOf("upi")).none { it in low }) {
            return "no-transaction-keyword"
        }
        return null
    }

    private fun extractAmount(body: String): Double? {
        val match = AMOUNT_RE.find(body) ?: return null
        return match.groupValues[1].replace(",", "").toDoubleOrNull()
    }

    private fun extractAccount(body: String): String? =
        ACCOUNT_RE.find(body)?.groupValues?.get(1)

    private fun extractMerchant(body: String): String? {
        var text = body
        // "Dr. Sharma" must not end the name at the abbreviation's dot.
        text = text.replace(Regex("""\b(Dr|Mr|Mrs|Ms)\."""), "$1")
        val upi = Regex("""UPI/\d+/([^/]+)/""", RegexOption.IGNORE_CASE).find(text)
        if (upi != null) return upi.groupValues[1].trim().titlecase()
        val terminator = """(?:\s+on\s|\s+via\s|\s+using\s|\s+UPI|\s+Avl|\.|$)"""
        val patterns = listOf(
            """\bpaid to\s+([A-Za-z][A-Za-z0-9 .&'\-]+?)$terminator""" to RegexOption.IGNORE_CASE,
            """\bto\s+([A-Za-z][A-Za-z0-9 .&'\-]+?)$terminator""" to RegexOption.IGNORE_CASE,
            """\btowards\s+([A-Za-z][A-Za-z0-9 .&'\-]+?)$terminator""" to RegexOption.IGNORE_CASE,
            // "for Apollo Pharmacy purchase": the merchant starts with
            // a capital (a lowercase "for recharge of ..." is not one).
            """\bfor\s+([A-Z][A-Za-z0-9 .&'\-]+?)(?:\s+purchase|\s+payment|\s+booking|\.|$)""" to null,
            """\bat\s+([A-Za-z][A-Za-z0-9 .&'\-]+?)$terminator""" to RegexOption.IGNORE_CASE,
            """\bfrom\s+([A-Za-z][A-Za-z0-9 .&'\-]+?)$terminator""" to RegexOption.IGNORE_CASE
        )
        for ((pattern, option) in patterns) {
            val regex = if (option == null) Regex(pattern) else Regex(pattern, option)
            val match = regex.find(text) ?: continue
            var name = match.groupValues[1].trim().trim('.')
            name = name.replace(Regex("""\s+\d{1,2}-[A-Za-z]{3}-\d{2}.*$"""), "").trim()
            val words = name.split(Regex("""\s+""")).toMutableList()
            while (words.isNotEmpty() && words.last().lowercase() in TRAILING_WORDS) {
                words.removeAt(words.lastIndex)
            }
            name = words.joinToString(" ")
            if (name.length > 1) return name.titlecase()
        }
        return null
    }

    fun suggestCategory(merchant: String?, body: String = ""): String {
        val haystack = "${merchant ?: ""} $body".lowercase()
        for ((category, keywords) in CATEGORY_KEYWORDS) {
            if (keywords.any { it in haystack }) return category
        }
        return "Other"
    }

    /**
     * Parse one bank/UPI SMS into a *pending* expense, or null.
     * Returns null (with the reason available from
     * [rejectionReason]) for OTPs, personal senders, and messages
     * without an amount or a transaction keyword.
     */
    fun parseSms(sender: String, body: String, date: Long = System.currentTimeMillis()): PendingExpense? {
        if (rejectionReason(sender, body) != null) return null
        val amount = extractAmount(body) ?: return null
        val low = body.lowercase()
        val type = if (CREDIT_WORDS.any { it in low }) "credit" else "debit"
        val merchant = extractMerchant(body)
        return PendingExpense(
            type = type,
            amount = amount,
            merchant = merchant,
            accountLast4 = extractAccount(body),
            category = suggestCategory(merchant, body),
            sender = normaliseSender(sender),
            date = date
        )
    }

    /** Mirror of Python's str.title(): first letter up, the rest down. */
    private fun String.titlecase(): String =
        split(" ").joinToString(" ") { word ->
            word.lowercase().replaceFirstChar { it.uppercaseChar() }
        }
}
