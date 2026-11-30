package com.peter.voiceassistant

/**
 * JVM tests for SmsExpenseParser (pure Kotlin, no Android classes).
 *
 * Run: scripts/run_kotlin_tests.sh
 * The fixtures mirror tests/test_v36a.py (Python peter/sms_expenses)
 * case-for-case, so the two implementations cannot drift silently.
 * Merchant comparison is the same loose check as the Python test
 * (periods stripped, lowercased, substring) — the parser drops the
 * dot in "Dr.", and Python's .title() capitalises after apostrophes
 * ("Domino'S") while Kotlin's does not; neither matters to the user.
 */
fun main() {
    var passed = 0
    var failed = 0
    fun check(name: String, cond: Boolean, detail: String = "") {
        if (cond) {
            passed++
            println("  [PASS] $name")
        } else {
            failed++
            println("  [FAIL] $name $detail")
        }
    }
    fun norm(s: String) = s.replace(".", "").lowercase()

    data class Case(
        val sender: String, val body: String, val amount: Double,
        val type: String, val merchant: String?, val category: String
    )
    val cases = listOf(
        Case("HDFCBK", "Rs.250 debited from A/c XX1234 on 30Nov26 towards Swiggy. Avl Bal Rs.12,345.00", 250.0, "debit", "Swiggy", "Food"),
        Case("AD-HDFCBK", "INR 1,500.00 credited to A/c XX5678 by UPI/123456789012/AMAZON/ from Amazon. Avl Bal Rs.50,000", 1500.0, "credit", "AMAZON", "Shopping"),
        Case("SBIBNK", "Dear Customer, Rs 99 debited from your SBI A/c XX9012 for UPI payment to Uber India. Ref 123456789012", 99.0, "debit", "Uber India", "Transport"),
        Case("ICICIB", "Rs.499.00 spent on your ICICI Bank Card XX3456 at NETFLIX on 29-Nov-26. Avl Bal Rs.8,000", 499.0, "debit", "NETFLIX", "Entertainment"),
        Case("AXISBK", "Rs 1,00,000 credited to A/c XX7890 towards salary from ABC Pvt Ltd on 30-Nov-26", 100000.0, "credit", null, "Other"),
        Case("KOTAKB", "You have paid Rs.120 to Zomato via UPI. UPI Ref No 123456789012", 120.0, "debit", "Zomato", "Food"),
        Case("VM-GPAYIN", "Rs.250 paid to Sharma Kirana Store via Google Pay UPI. UPI Ref 123456789012", 250.0, "debit", "Sharma Kirana Store", "Shopping"),
        Case("BP-PHONEPE", "Rs 75.00 debited from your account for recharge of 9876543210 via PhonePe", 75.0, "debit", null, "Recharge"),
        Case("JM-PAYTMB", "Rs.350 debited from Paytm Wallet for payment to Domino's Pizza", 350.0, "debit", "Domino's Pizza", "Food"),
        Case("BOI", "Rs.2,000 withdrawn from ATM XX1122 on 30-Nov-26. Avl Bal Rs.15,000", 2000.0, "debit", null, "Other"),
        Case("IDFCFB", "Rs 450.00 debited for electricity bill payment via UPI to BSES Rajdhani", 450.0, "debit", "BSES Rajdhani", "Utilities"),
        Case("FEDERAL", "Rs 299 debited from A/c XX3344 for Apollo Pharmacy purchase", 299.0, "debit", "Apollo Pharmacy", "Health"),
        Case("UNIONB", "Rs 1,200 credited to your account from UPI/123456789012/Udemy/ for course refund", 1200.0, "credit", "Udemy", "Education"),
        Case("CANBNK", "INR 89.00 debited from A/c XX5566 towards Ola Cabs ride", 89.0, "debit", "Ola Cabs", "Transport"),
        Case("PNB", "Rs.5,000 debited from A/c XX7788 for payment to BigBasket", 5000.0, "debit", "BigBasket", "Shopping"),
        Case("YESBNK", "Rs 199.00 spent at PVR Cinemas using your YES Bank card XX9900", 199.0, "debit", "PVR Cinemas", "Entertainment"),
        Case("INDUSBK", "Rs.60 debited for metro card recharge via UPI", 60.0, "debit", null, "Recharge"),
        Case("CENTRLBK", "Rs 3,500 credited to A/c XX2233 by NEFT from employer", 3500.0, "credit", null, "Other"),
        Case("IOB", "Rs 140 debited from A/c XX4455 for payment to IRCTC train ticket booking", 140.0, "debit", "IRCTC", "Transport"),
        Case("UCOBNK", "Rs 800 debited for payment to Dr. Sharma Clinic consultation fee", 800.0, "debit", "Dr. Sharma Clinic", "Health")
    )
    for (c in cases) {
        val r = SmsExpenseParser.parseSms(c.sender, c.body)
        check("accept ${c.sender} ${c.amount}", r != null, c.body)
        if (r == null) continue
        check("  pending=true", r.pending)
        check("  amount ${c.amount}", r.amount == c.amount, "got ${r.amount}")
        check("  type ${c.type}", r.type == c.type, "got ${r.type}")
        check("  category ${c.category}", r.category == c.category, "got ${r.category}")
        if (c.merchant != null) {
            check(
                "  merchant ~${c.merchant}",
                r.merchant != null && norm(c.merchant) in norm(r.merchant!!),
                "got ${r.merchant}"
            )
        }
        check("  body never in result", c.body !in r.toString())
    }

    val rejected = listOf(
        "HDFCBK" to "Your OTP is 482913 for login. Do not share it with anyone.",
        "AD-HDFCBK" to "OTP 482913 is your verification code for HDFC Bank login.",
        "AMAZONP" to "Your Amazon OTP is 123456. Valid for 10 minutes.",
        "RAHUL" to "Rs 500 bhej diya, check kar lo",
        "9876543210" to "Rs.500 paid to you via UPI",
        "MOM" to "Beta, Rs 1000 bhej diye hain",
        "HDFCBK" to "Your account statement is ready. Visit the app to view it.",
        "SBIBNK" to "Dear customer, your KYC is pending. Please visit the branch.",
        "ICICIB" to "Thank you for banking with us. Have a great day!",
        "GPAYIN" to "Your Google Pay balance is Rs 0. Add money to pay."
    )
    for ((sender, body) in rejected) {
        val r = SmsExpenseParser.parseSms(sender, body)
        check("reject $sender", r == null, body)
        check(
            "  reason for $sender",
            SmsExpenseParser.rejectionReason(sender, body) != null
        )
    }

    check("normalise AD-HDFCBK", SmsExpenseParser.normaliseSender("AD-HDFCBK") == "HDFCBK")
    check("normalise VM-GPAYIN", SmsExpenseParser.normaliseSender("VM-GPAYIN") == "GPAYIN")
    check("isBankSender AD-HDFCBK", SmsExpenseParser.isBankSender("AD-HDFCBK"))
    check("isBankSender GPAYIN", SmsExpenseParser.isBankSender("GPAYIN"))
    check("not bank sender RAHUL", !SmsExpenseParser.isBankSender("RAHUL"))
    check("category Swiggy", SmsExpenseParser.suggestCategory("Swiggy", "") == "Food")
    check("category ola", SmsExpenseParser.suggestCategory(null, "paid for ola ride") == "Transport")
    check("category other", SmsExpenseParser.suggestCategory(null, "random words") == "Other")

    println("SmsExpenseParserTest: $passed passed, $failed failed")
    if (failed > 0) throw AssertionError("$failed check(s) failed")
}
