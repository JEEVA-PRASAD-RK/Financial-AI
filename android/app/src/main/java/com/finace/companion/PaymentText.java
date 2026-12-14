package com.finace.companion;

/**
 * The words in a payment alert: "₹240 at Swiggy". Plain Java on purpose, so
 * PaymentTextTest runs without a phone. The server writes the same sentence
 * (backend/phone.py) once the payment has reached it.
 */
public final class PaymentText {

    private PaymentText() { }

    /** 123456 → "₹1,23,456" */
    public static String rupees(double value) {
        String digits = String.valueOf(Math.round(Math.abs(value)));
        if (digits.length() <= 3) return "₹" + digits;
        String tail = digits.substring(digits.length() - 3);
        String head = digits.substring(0, digits.length() - 3);
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < head.length(); i++) {
            if (i > 0 && (head.length() - i) % 2 == 0) out.append(',');
            out.append(head.charAt(i));
        }
        return "₹" + out + "," + tail;
    }

    public static String title(double amount, String type, String who) {
        if ("CREDIT".equals(type)) return rupees(amount) + " received";
        return who == null || who.isEmpty() ? rupees(amount) + " paid" : rupees(amount) + " at " + who;
    }

    /** The widget's big number, or null when there is nothing to show yet. */
    public static String safeToday(boolean ready, double safeToday) {
        return ready ? rupees(Math.max(0, safeToday)) : null;
    }
}
