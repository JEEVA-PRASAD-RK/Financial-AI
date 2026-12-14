package com.finace.companion;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

import org.junit.Test;

public class PaymentTextTest {

    @Test public void amountsAreGroupedTheIndianWay() {
        assertEquals("₹0", PaymentText.rupees(0));
        assertEquals("₹240", PaymentText.rupees(240.4));
        assertEquals("₹1,160", PaymentText.rupees(1160));
        assertEquals("₹12,345", PaymentText.rupees(12345));
        assertEquals("₹1,23,456", PaymentText.rupees(-123456));
        assertEquals("₹1,23,45,678", PaymentText.rupees(12345678));
    }

    @Test public void titleSaysWhatHappened() {
        assertEquals("₹240 at Swiggy", PaymentText.title(240, "DEBIT", "Swiggy"));
        assertEquals("₹500 paid", PaymentText.title(500, "DEBIT", null));
        assertEquals("₹50,000 received", PaymentText.title(50000, "CREDIT", "ACME"));
    }

    @Test public void widgetNeverShowsLessThanNothing() {
        assertEquals("₹0", PaymentText.safeToday(true, -300));
        assertNull(PaymentText.safeToday(false, 100));
    }

    @Test public void aRealMessageBecomesAnAlertTitle() {
        TransactionParser.ParsedTransaction t = TransactionParser.parse("VK-HDFCBK",
                "Rs.240.00 debited from A/c XX1234 on 12-12-26 to VPA swiggy@icici. UPI Ref 412345678901");
        assertEquals("₹240 at swiggy@icici", PaymentText.title(t.amount, t.type, t.counterparty));
    }
}
