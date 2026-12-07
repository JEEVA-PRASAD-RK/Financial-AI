
package com.finace.companion;

import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class TransactionParser {

    private static final Pattern AMOUNT_PATTERN = Pattern.compile(
            "(?i)(?:₹|INR\\s*|Rs\\.?\\s*)"
                    + "([0-9,]+(?:\\.[0-9]{1,2})?)"
                    + "|([0-9,]+(?:\\.[0-9]{1,2})?)\\s*(?:INR|Rs\\.?|rupees)"
    );

    private static final Pattern ACCOUNT_PATTERN = Pattern.compile(
            "(?i)(?:A/?C|account|card)\\s*(?:no\\.?|number)?\\s*"
                    + "(?:XX|X{2,}|\\*+)?([0-9]{4})"
    );

    private static final Pattern REFERENCE_PATTERN = Pattern.compile(
            "(?i)(?:UPI\\s*(?:ref|reference)|UTR|RRN|txn\\s*id|transaction\\s*id)"
                    + "\\s*[:#-]?\\s*([A-Z0-9]{6,})"
    );

    private static final Pattern COUNTERPARTY_PATTERN = Pattern.compile(
            "(?i)\\b(?:to|from)\\s+([A-Za-z0-9 .&_-]{2,60})"
    );
    private static final Pattern PAID_YOU_SENDER_PATTERN = Pattern.compile(
            "(?i)(?:^|[:.!?]\\s*)([A-Za-z][A-Za-z0-9 .&'-]{1,59}?)\\s+(?:has\\s+)?paid you\\b");
    private static final Pattern CREDIT_EVENT = Pattern.compile(
            "(?i)\\b(paid you|has paid you|sent you|received|credited|deposited|refunded|refund|cashback|credit)\\b");
    private static final Pattern DEBIT_EVENT = Pattern.compile(
            "(?i)\\b(debited|withdrawn|you sent|you paid|sent to|paid to|payment sent|sent from your|paid from your|spent|purchase|purchased|transferred|deducted|debit)\\b"
                    + "|\\b(?:sent|paid)\\s+(?:rs\\.?\\s*|inr\\s*|\\x{20B9}\\s*)");
    private static final Pattern COUNTERPARTY_STOP = Pattern.compile(
            "(?i)\\s*(?:\\.?\\s*(?:rrn|utr|upi\\s*(?:ref|reference)|avl\\s+bal|available\\s+balance)|"
                    + "\\s+(?:on|via|using|ref|through|for|at)\\b|[,;]).*$");

    private static final Pattern SKIP_PATTERN = Pattern.compile(
            "\\b(will be debited|to be debited|is due|due on|due date|minimum (?:amount )?due|payment due|"
                    + "requested money|request(?:ed)? (?:money|payment)|collect request|reminder|"
                    + "statement (?:is|has been) generated|failed|declined|unsuccessful|e-?mandate)\\b");

    public static ParsedTransaction parse(String title, String message) {

        if (message == null) {
            message = "";
        }

        String text = (title == null ? "" : title) + " " + message;
        String normalized = text.toLowerCase(Locale.ROOT);

        // Ignore OTPs, reminders and payments that didn't go through.
        if (normalized.matches("(?s).*\\b(otp|one[- ]time password|verification code|"
                + "authentication code|login code)\\b.*")
                || SKIP_PATTERN.matcher(normalized).find()) {
            return null;
        }

        // Require clear transaction-related wording.
        // Use the first explicit transaction event. Notifications often include
        // generic titles such as "view" alongside the actual bank message.
        String eventText = message;
        Matcher creditEvent = CREDIT_EVENT.matcher(eventText);
        Matcher debitEvent = DEBIT_EVENT.matcher(eventText);
        boolean hasCredit = creditEvent.find();
        boolean hasDebit = debitEvent.find();
        if (!hasCredit && !hasDebit) {
            eventText = title == null ? "" : title;
            creditEvent = CREDIT_EVENT.matcher(eventText);
            debitEvent = DEBIT_EVENT.matcher(eventText);
            hasCredit = creditEvent.find();
            hasDebit = debitEvent.find();
        }
        boolean credit = hasCredit && (!hasDebit || creditEvent.start() < debitEvent.start());
        boolean debit = hasDebit && (!hasCredit || debitEvent.start() < creditEvent.start());

        if (!debit && !credit) {
            return null;
        }

        Matcher amountMatcher = AMOUNT_PATTERN.matcher(text);

        if (!amountMatcher.find()) {
            return null;
        }

        String amountText = amountMatcher.group(1) != null
                ? amountMatcher.group(1)
                : amountMatcher.group(2);

        double amount;

        try {
            amount = Double.parseDouble(amountText.replace(",", ""));
        } catch (NumberFormatException e) {
            return null;
        }

        if (amount <= 0) {
            return null;
        }

        String accountLast4 = findGroup(ACCOUNT_PATTERN, text);
        String reference = findGroup(REFERENCE_PATTERN, text);
        String counterparty = findGroup(PAID_YOU_SENDER_PATTERN, message);
        if (counterparty == null) counterparty = findGroup(COUNTERPARTY_PATTERN, message);
        if (counterparty == null) counterparty = findGroup(COUNTERPARTY_PATTERN, title == null ? "" : title);
        if (counterparty != null) {
            counterparty = COUNTERPARTY_STOP.matcher(counterparty).replaceFirst("")
                    .replaceAll("[.,;]+$", "")
                    .trim();
            if (counterparty.matches("(?i)view|details|notification|bank|transaction|payment|account")) {
                counterparty = null;
            }
        }

        return new ParsedTransaction(
                amount,
                debit ? "DEBIT" : "CREDIT",
                accountLast4,
                reference,
                counterparty
        );
    }

    private static String findGroup(Pattern pattern, String text) {
        Matcher matcher = pattern.matcher(text);

        while (matcher.find()) {
            String value = matcher.group(1).trim();

            String normalized = value.toLowerCase(Locale.ROOT);

            if (normalized.equals("your account")
                    || normalized.equals("account")
                    || normalized.equals("bank account")
                    || normalized.startsWith("account xx")
                    || normalized.startsWith("account x")) {
                continue;
            }

            return value;
        }

        return null;
    }

    public static class ParsedTransaction {

        public final double amount;
        public final String type;
        public final String accountLast4;
        public final String reference;
        public final String counterparty;

        public ParsedTransaction(
                double amount,
                String type,
                String accountLast4,
                String reference,
                String counterparty
        ) {
            this.amount = amount;
            this.type = type;
            this.accountLast4 = accountLast4;
            this.reference = reference;
            this.counterparty = counterparty;
        }
    }
}
