package com.finace.companion;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;

import org.junit.Test;

/** Real message shapes from Indian banks and payment apps. */
public class TransactionParserTest {

    private static void check(String title, String message, String type, double amount, String account, String reference, String who) {
        TransactionParser.ParsedTransaction t = TransactionParser.parse(title, message);
        assertNotNull(message, t);
        assertEquals(message, type, t.type);
        assertEquals(message, amount, t.amount, 0.001);
        assertEquals(message, account, t.accountLast4);
        assertEquals(message, reference, t.reference);
        assertEquals(message, who, t.counterparty);
    }

    private static void ignored(String title, String message) {
        assertNull(message, TransactionParser.parse(title, message));
    }

    @Test public void moneyOut() {
        check("VM-HDFCBK", "Sent Rs.250.00 From HDFC Bank A/C *1234 To SWIGGY On 12/12/26 Ref 634512345678", "DEBIT", 250, "1234", "634512345678", "SWIGGY");
        check("VM-HDFCBK", "Rs.500.00 debited from A/c XX1234 on 12-12-26 to VPA swiggy@icici. UPI Ref 634512345678", "DEBIT", 500, "1234", "634512345678", "swiggy@icici");
        check("AX-ICICIB", "ICICI Bank Acct XX123 debited for Rs 120.00 on 12-Dec-26; UBER INDIA credited. UPI:634512345679.", "DEBIT", 120, "123", "634512345679", "UBER INDIA");
        check("AX-HDFCBK", "Rs 1,299 spent on HDFC Bank Card x4321 at AMAZON on 2026-12-12. Avl limit Rs 48,000", "DEBIT", 1299, "4321", null, "AMAZON");
        check("PhonePe", "Paid ₹99 to Zomato", "DEBIT", 99, null, null, "Zomato");
        check("VM-KOTAKB", "Sent Rs.80.00 from Kotak Bank AC X1234 to chaipoint@ybl on 12-12-26. UPI Ref 634500000001.", "DEBIT", 80, "1234", "634500000001", "chaipoint@ybl");
    }

    @Test public void amountWithoutCurrency() {
        check("VM-SBIINB", "Dear UPI user A/C X1234 debited by 45.0 on date 12Dec26 trf to RAJU TEA STALL Refno 634512345680", "DEBIT", 45, "1234", "634512345680", "RAJU TEA STALL");
    }

    @Test public void balanceIsNeverThePayment() {
        check("VM-KOTAKB", "Alert: Avl Bal in A/c XX1234 is Rs 10,000.00 after Rs 300 debited towards ZOMATO", "DEBIT", 300, "1234", null, "ZOMATO");
        check("JD-SBIUPI", "Your A/C XXXXX1234 Credited INR 5,000.00 on 12/12/26 -Deposit by transfer from RAVI KUMAR. Avl Bal INR 12,000.00", "CREDIT", 5000, "1234", null, "RAVI KUMAR");
    }

    @Test public void moneyIn() {
        check("Google Pay", "Ravi Kumar paid you ₹200.00", "CREDIT", 200, null, null, "Ravi Kumar");
        check("VM-HDFCBK", "Refund of Rs 250.00 credited to your A/c XX1234 from FLIPKART on 12-12-26", "CREDIT", 250, "1234", null, "FLIPKART");
        check("AX-AXISBK", "INR 72000.00 credited to A/c no. XX9876 on 01-12-26. Info- NEFT/ACME TECH", "CREDIT", 72000, "9876", null, null);
    }

    @Test public void cashFromAnAtm() {
        check("VM-HDFCBK", "UPDATE: Rs 2,000.00 withdrawn from ATM at MG ROAD from A/c XX1234", "DEBIT", 2000, "1234", null, "ATM withdrawal");
    }

    @Test public void offersAreNotIncome() {
        ignored("Paytm", "Get Rs 500 cashback on your next recharge! Use code SAVE500");
        ignored("CRED", "You are eligible for a pre-approved credit of ₹5,00,000. Apply now");
        ignored("VM-HDFCBK", "Personal loan of Rs 3,00,000 can be credited to your account in 10 sec. Click now");
    }

    @Test public void notYetOrNeverHappened() {
        ignored("AD-PAYTMB", "Rs 250 refund for order 123 will be credited in 5-7 days");
        ignored("VM-HDFCBK", "Rs 649 will be debited for NETFLIX on 15-12-26");
        ignored("VM-HDFCBK", "Transaction of Rs 900 at AMAZON declined due to insufficient balance");
        ignored("VM-HDFCBK", "123456 is the OTP for Rs 900 spent at AMAZON");
        ignored("VM-HDFCBK", "Your Credit Card XX9876 payment of Rs 4,500 is due on 18-12-26");
    }

    @Test public void cardBillReceiptsAreNotIncomeOrSpending() {
        ignored("VM-AXISBK", "INR 15000 paid towards your Credit Card XX9876. Thank you");
        ignored("VM-HDFCBK", "Payment of Rs 15,000 received towards your HDFC Bank Credit Card XX9876");
    }

    @Test public void ordinaryTextIsIgnored() {
        ignored("Mum", "Call me when you are free");
        ignored(null, null);
    }
}
