package com.finace.companion;

import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.Set;

/**
 * Only notifications from these payment and bank apps are read. A chat or
 * shopping message that says "paid ₹500" must never become a transaction.
 *
 * SMS apps are left out on purpose: bank SMS come in through FinaceSmsReceiver,
 * and reading the SMS app's notification as well would count them twice.
 * To add an app, find its package name in its Play Store link (…?id=PACKAGE).
 */
public final class PaymentApps {

    private PaymentApps() { }

    private static final Set<String> ALLOWED = Collections.unmodifiableSet(new HashSet<>(Arrays.asList(
            // UPI apps
            "com.google.android.apps.nbu.paisa.user", // Google Pay
            "com.phonepe.app",                         // PhonePe
            "net.one97.paytm",                         // Paytm
            "in.org.npci.upiapp",                      // BHIM
            "com.dreamplug.androidapp",                // CRED
            "in.amazon.mShop.android.shopping",        // Amazon Pay (inside the Amazon app)
            "com.mobikwik_new",                        // MobiKwik
            "com.naviapp",                             // Navi
            "money.super.payments",                    // super.money
            // Banks and neo-banks
            "com.sbi.lotusintouch",                    // SBI YONO
            "com.snapwork.hdfc",                       // HDFC Bank
            "com.csam.icici.bank.imobile",             // ICICI iMobile
            "com.axis.mobile",                         // Axis Mobile
            "com.msf.kbank.mobile",                    // Kotak
            "money.jupiter",                           // Jupiter
            "com.epifi.paisa",                         // Fi
            "com.indianbank.indoasis",                 // Indian Bank IndOASIS
            "com.canarabank.mobility"                  // Canara ai1
    )));

    public static boolean isAllowed(String packageName) {
        return packageName != null && ALLOWED.contains(packageName);
    }
}
