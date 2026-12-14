package com.finace.companion;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Reads one bank SMS or payment-app notification.
 *
 * Returns null for anything that isn't money that really moved: codes,
 * reminders, offers, failed payments and card-bill receipts. Plain Java on
 * purpose, so TransactionParserTest runs without a phone. The server has the
 * same rules for pasted messages (backend/imports.py); change both together.
 */
public class TransactionParser {

    private static final String CURRENCY = "(?:₹|\\bINR|\\bRs\\b\\.?)\\s*";
    private static final String NUMBER = "([0-9][0-9,]*(?:\\.[0-9]{1,2})?)";

    private static final Pattern AMOUNT = Pattern.compile(
            "(?i)" + CURRENCY + NUMBER + "|" + NUMBER + "\\s*(?:INR|Rs\\b\\.?|rupees)");
    // SBI writes "debited by 45.0", without Rs.
    private static final Pattern BARE_AMOUNT = Pattern.compile(
            "(?i)\\b(?:debited|credited|withdrawn)\\s+(?:by|with|for|of)\\s+" + NUMBER + "(?![0-9/-])");
    // "Avl Bal in A/c XX1234 is Rs 10,000" and "Avl limit Rs 48,000" are never the payment.
    private static final Pattern BALANCE = Pattern.compile(
            "(?i)\\b(?:avl|avbl|avail|available|clear|closing|current|total|updated|new)?\\.?\\s*"
                    + "(?:bal(?:ance)?|limit|lmt)\\b\\.?(?:\\s+in\\s+[^.;]{0,30}?)?\\s*(?:is|:|-)?\\s*" + CURRENCY + NUMBER);

    private static final Pattern ACCOUNT = Pattern.compile(
            "(?i)\\b(?:A/?C|acct|account|card)\\s*(?:no\\.?|number)?\\s*(?:ending(?:\\s+(?:with|in))?)?\\s*[:-]?\\s*"
                    + "[Xx*.]*\\s*([0-9]{3,16})\\b");
    private static final Pattern REFERENCE = Pattern.compile(
            "(?i)\\b(?:UPI(?:\\s*ref(?:erence)?)?|ref(?:erence)?|UTR|RRN|IMPS|NEFT|txn\\s*id|transaction\\s*id)"
                    + "\\s*(?:no\\b\\.?|number)?\\s*[:#./-]?\\s*(?=[A-Z0-9]*[0-9]{4})([A-Z0-9]{6,22})\\b");

    private static final Pattern CREDIT_EVENT = Pattern.compile(
            "(?i)\\b(?:paid you|sent you|received|credited|deposited|refunded|refund|cashback|credit)\\b");
    private static final Pattern DEBIT_EVENT = Pattern.compile(
            "(?i)\\b(?:debited|withdrawn|you sent|you paid|sent to|paid to|payment sent|sent from|paid from|spent|"
                    + "purchase|purchased|transferred|deducted|debit)\\b|\\b(?:sent|paid)\\s+(?:rs\\b|inr\\b|₹)"
                    + "|" + "(?:₹|\\bINR|\\bRs\\b\\.?)\\s*[0-9][0-9,.]*\\s+(?:paid|sent)\\b(?!\\s+you)");

    private static final Pattern SKIP = Pattern.compile("(?i)"
            // codes, reminders and payments that didn't happen
            + "\\b(?:otp|one[- ]time password|verification code|authentication code|login code|"
            + "is due|due on|due date|minimum (?:amount )?due|payment due|requested money|"
            + "request(?:ed)? (?:money|payment)|collect request|reminder|statement (?:is|has been) generated|"
            + "failed|declined|unsuccessful|could not be (?:processed|completed)|e-?mandate)\\b"
            // not yet, or only maybe
            + "|\\b(?:will|shall|may|can|to)\\s+be\\s+(?:auto[- ]?)?(?:credited|debited|deducted|refunded|deposited)\\b"
            // offers
            + "|\\b(?:pre-?approved|eligible|apply now|use code|promo ?code|loan offer|personal loan of|instant loan|"
            + "flat \\S+ off|cashback (?:offer|on your next)|win up ?to|stand a chance)\\b"
            + "|\\b(?:get|win|earn)\\s+(?:up ?to\\s+|flat\\s+)?(?:rs\\b|inr\\b|₹)");
    // The card company thanking you for paying its bill: the bank's own message already records it.
    private static final Pattern CARD_BILL = Pattern.compile(
            "(?i)\\b(?:paid|payment|received|credited)\\b[^.;]{0,60}\\b(?:towards|for|to|on)\\s+(?:your\\s+)?(?:[A-Z]+\\s+){0,3}credit\\s+card\\b");
    private static final Pattern CARD_NAME = Pattern.compile("(?i)\\b(?:credit|debit)\\s+card\\b");

    private static final String NAME = "([A-Za-z0-9][A-Za-z0-9 .&@'*_-]{1,59})";
    private static final Pattern PAID_YOU = Pattern.compile(
            "(?i)(?:^|[:.!?]\\s*)([A-Za-z][A-Za-z0-9 .&'-]{1,59}?)\\s+(?:has\\s+)?(?:paid|sent) you\\b");
    private static final Pattern OTHER_SIDE_CREDITED = Pattern.compile("(?i);\\s*([A-Za-z][A-Za-z0-9 .&'-]{1,59}?)\\s+credited\\b");
    private static final Pattern[] PAID_TO = {
            OTHER_SIDE_CREDITED,
            Pattern.compile("(?i)\\b(?:to|towards)\\s+(?:VPA\\s+)?" + NAME),
            Pattern.compile("(?i)\\bat\\s+" + NAME),
    };
    private static final Pattern[] CAME_FROM = {
            Pattern.compile("(?i)\\b(?:from|by)\\s+(?:VPA\\s+)?" + NAME),
    };
    private static final Pattern NAME_END = Pattern.compile(
            "(?i)\\s*(?:[.]\\s+.*|\\b(?:rrn|utr|refno|ref|upi|txn|avl|avbl|available|bal)\\b.*|"
                    + "\\b(?:on|via|using|through|for|at|from|dated|is|has|was|thank|thanks)\\b.*)$");
    private static final Pattern NOT_A_NAME = Pattern.compile(
            "(?i)^(?:your\\b|you\\b|a/?c\\b|acct\\b|account\\b|card\\b|bank\\b|x+[0-9]+|[0-9 .-]+$|"
                    + "view$|details$|notification$|transaction$|payment$|upi$|transfer$|the$)"
                    + "|\\bbank (?:a/?c|acct|account|card)\\b|\\bbank a$");

    public static ParsedTransaction parse(String title, String message) {
        String heading = title == null ? "" : title;
        String body = (message == null ? "" : message).replaceAll("\\s+", " ").trim();
        String text = (heading + " " + body).trim();

        if (SKIP.matcher(text).find() || CARD_BILL.matcher(body).find()) return null;

        // The first event word says which way the money went ("debited ...; UBER
        // credited" is money out). Look in the message first: titles are often generic.
        Boolean credit = direction(body);
        if (credit == null) credit = direction(heading);
        if (credit == null) return null;

        Double amount = amountIn(text);
        if (amount == null || amount <= 0) return null;

        String account = first(ACCOUNT, text);
        if (account != null && account.length() > 4) account = account.substring(account.length() - 4);
        return new ParsedTransaction(amount, credit ? "CREDIT" : "DEBIT", account,
                first(REFERENCE, text), counterparty(credit, heading, body));
    }

    /** TRUE for money in, FALSE for money out, null when nothing says. */
    private static Boolean direction(String text) {
        String plain = CARD_NAME.matcher(text).replaceAll("card");
        Matcher in = CREDIT_EVENT.matcher(plain);
        Matcher out = DEBIT_EVENT.matcher(plain);
        boolean hasIn = in.find(), hasOut = out.find();
        if (!hasIn && !hasOut) return null;
        return hasIn && (!hasOut || in.start() < out.start());
    }

    private static Double amountIn(String text) {
        String withoutBalance = BALANCE.matcher(text).replaceAll(" ; ");
        Matcher match = AMOUNT.matcher(withoutBalance);
        String found = null;
        if (match.find()) found = match.group(1) != null ? match.group(1) : match.group(2);
        if (found == null) found = first(BARE_AMOUNT, withoutBalance);
        if (found == null) return null;
        try {
            return Double.parseDouble(found.replace(",", ""));
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private static String counterparty(boolean credit, String heading, String body) {
        if (credit) {
            String sender = first(PAID_YOU, body);
            if (sender != null) return sender;
        } else if (Pattern.compile("(?i)\\bwithdrawn\\b|\\bATM\\b").matcher(body).find()) {
            return "ATM withdrawal";
        }
        for (String text : new String[]{body, heading}) {
            for (Pattern pattern : credit ? CAME_FROM : PAID_TO) {
                Matcher match = pattern.matcher(text);
                int at = 0;
                while (match.find(at)) {
                    String name = NAME_END.matcher(match.group(1)).replaceFirst("")
                            .replaceAll("[\\s.,;*-]+$", "").trim();
                    if (name.length() >= 2 && !NOT_A_NAME.matcher(name).find()) return name;
                    at = match.start(1); // a wrong guess must not hide the next "to ..."
                }
            }
        }
        return null;
    }

    private static String first(Pattern pattern, String text) {
        Matcher matcher = pattern.matcher(text);
        return matcher.find() ? matcher.group(1).trim() : null;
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
