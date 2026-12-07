(function (global) {
    'use strict';

    async function markPaid(notification, options) {
        const config = options || {};
        if (!notification) throw new Error('Notification not found.');

        const amount = Number(notification.amount);
        let outstanding = Number(notification.outstanding);
        let result = null;
        if (!Number.isFinite(amount) || amount <= 0) {
            throw new Error('This reminder has invalid payment details.');
        }

        if (config.userId != null) {
            if (!notification.itemId) throw new Error('This reminder cannot be linked to a payment record.');
            const itemId = Number(notification.itemId);
            if (!Number.isInteger(itemId) || itemId <= 0) {
                throw new Error('This reminder has invalid payment details.');
            }
            if (!config.apiBase) throw new Error('Payment service is unavailable.');

            const formData = new FormData();
            formData.append('user_id', config.userId);
            formData.append('amount_paid', amount);
            const response = await fetch(`${config.apiBase}/networth/record-payment/${encodeURIComponent(itemId)}`, {
                method: 'POST',
                body: formData
            });
            let payload = null;
            try { payload = await response.json(); } catch (_) {}
            if (!response.ok) throw new Error(payload && payload.detail ? payload.detail : 'Payment could not be recorded.');

            outstanding = Number(payload && payload.new_value);
            if (!Number.isFinite(outstanding) || outstanding < 0) {
                throw new Error('Payment response did not include an updated balance.');
            }
            result = payload;
        } else {
            if (!config.allowLocalOnly) throw new Error('Payment could not be recorded.');
            // Paying a liability lowers what is owed; confirming an asset
            // contribution (SIP, EPF…) adds to the holding.
            if (Number.isFinite(outstanding)) {
                outstanding = notification.entryType === 'asset'
                    ? outstanding + amount
                    : Math.max(0, outstanding - amount);
            }
        }

        return {
            notification: {
                ...notification,
                status: 'paid',
                isWarning: false,
                isRead: true,
                outstanding: Number.isFinite(outstanding) ? outstanding : notification.outstanding,
                updatedAt: new Date().toISOString()
            },
            result
        };
    }

    function markNotYet(notification, nowValue) {
        if (!notification) throw new Error('Notification not found.');
        const now = nowValue ? new Date(nowValue) : new Date();
        const snoozeCount = (Number(notification.snoozeCount) || 0) + 1;
        const updated = {
            ...notification,
            snoozeCount,
            isRead: false,
            updatedAt: now.toISOString()
        };

        if (snoozeCount === 1) {
            const until = new Date(now);
            until.setDate(until.getDate() + 15);
            updated.snoozeUntil = until.toISOString();
            updated.status = 'snoozed';
            return { notification: updated, message: 'Reminder snoozed for 15 days.' };
        }
        if (snoozeCount === 2) {
            const monthEnd = new Date(now.getFullYear(), now.getMonth() + 1, 0);
            monthEnd.setDate(monthEnd.getDate() - 1);
            updated.snoozeUntil = monthEnd.toISOString();
            updated.status = 'snoozed';
            return { notification: updated, message: 'We’ll remind you again before month end.' };
        }

        updated.isWarning = true;
        updated.status = 'warned';
        updated.snoozeUntil = null;
        return { notification: updated, message: 'Reminder escalated — please pay before month end.' };
    }

    global.FinaceNotificationActions = Object.freeze({ markPaid, markNotYet });
})(window);
