"""Versioned schema migrations.

Each migration runs once and is recorded in ``schema_migrations``. A MySQL
named lock makes it safe when several workers start at the same time.
Statements tolerate "already exists" errors so databases created by older
versions (which used CREATE TABLE IF NOT EXISTS at startup) upgrade cleanly.

Add a new migration by appending ``(version, name, [statements])`` to
``MIGRATIONS``. Never edit a migration that has already shipped.

(Alembic would need SQLAlchemy, which this project doesn't use; this keeps
the same "numbered, recorded, run once" guarantees with the existing driver.)
"""

from __future__ import annotations

import logging

import mysql.connector

from . import db

logger = logging.getLogger(__name__)

# 1050 table exists, 1060 duplicate column, 1061 duplicate key name,
# 1068 multiple primary key, 1826 duplicate foreign key.
TOLERATED_ERRORS = {1050, 1060, 1061, 1068, 1826}

BASELINE = [
    """CREATE TABLE IF NOT EXISTS metal_rates (
        id INT AUTO_INCREMENT PRIMARY KEY,
        date DATE NOT NULL,
        metal VARCHAR(20) NOT NULL,
        karat VARCHAR(20) NOT NULL,
        price INT NOT NULL,
        UNIQUE KEY uq_date_metal_karat (date, metal, karat)
    )""",
    """CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY,
        full_name VARCHAR(120) NOT NULL,
        email VARCHAR(180) NOT NULL UNIQUE,
        dob DATE,
        password_hash VARCHAR(255) NOT NULL,
        is_verified TINYINT(1) DEFAULT 0,
        password_changed_at DATETIME NULL DEFAULT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )""",
    "ALTER TABLE users ADD COLUMN password_changed_at DATETIME NULL DEFAULT NULL",
    """CREATE TABLE IF NOT EXISTS otp_tokens (
        id INT AUTO_INCREMENT PRIMARY KEY,
        email VARCHAR(180) NOT NULL,
        otp VARCHAR(10) NOT NULL,
        expires_at DATETIME NOT NULL,
        used TINYINT(1) DEFAULT 0,
        INDEX idx_email (email)
    )""",
    "CREATE INDEX idx_otp_expires ON otp_tokens (expires_at)",
    """CREATE TABLE IF NOT EXISTS password_reset_tokens (
        token_hash CHAR(64) PRIMARY KEY,
        user_id INT NOT NULL,
        expires_at DATETIME NOT NULL,
        used_at DATETIME DEFAULT NULL,
        INDEX idx_reset_user (user_id)
    )""",
    """CREATE TABLE IF NOT EXISTS auth_rate_limits (
        scope VARCHAR(48) NOT NULL,
        subject_hash CHAR(64) NOT NULL,
        window_started_at DATETIME NOT NULL,
        request_count INT UNSIGNED NOT NULL DEFAULT 0,
        PRIMARY KEY (scope, subject_hash)
    )""",
    "CREATE INDEX idx_rate_window ON auth_rate_limits (window_started_at)",
    """CREATE TABLE IF NOT EXISTS user_profiles (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL UNIQUE,
        monthly_income DECIMAL(12,2) DEFAULT 0,
        monthly_expense DECIMAL(12,2) DEFAULT 0,
        gender VARCHAR(40),
        work_field VARCHAR(80),
        has_insurance VARCHAR(40),
        emergency_fund VARCHAR(60),
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS user_statements (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        uploaded_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        period_label VARCHAR(100),
        total_income DECIMAL(14,2) DEFAULT 0,
        total_expense DECIMAL(14,2) DEFAULT 0,
        transactions_json MEDIUMTEXT,
        cat_totals_json TEXT,
        INDEX idx_stmt_user (user_id)
    )""",
    """CREATE TABLE IF NOT EXISTS user_suggestions (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        suggestion_text TEXT NOT NULL,
        suggestion_type VARCHAR(50) DEFAULT 'general',
        is_starred TINYINT(1) DEFAULT 0,
        is_read TINYINT(1) DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        source VARCHAR(50) DEFAULT 'ai_analysis',
        INDEX idx_sugg_user (user_id),
        INDEX idx_sugg_starred (is_starred),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS user_income_sources (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        source_name VARCHAR(120) NOT NULL,
        monthly_amount DECIMAL(12,2) DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        INDEX idx_income_user (user_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS user_budgets (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        category VARCHAR(100) NOT NULL,
        amount DECIMAL(12,2) DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        UNIQUE KEY uq_user_category (user_id, category),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
]

FEATURES_2026_11 = [
    """CREATE TABLE IF NOT EXISTS refresh_tokens (
        token_hash CHAR(64) PRIMARY KEY,
        user_id INT NOT NULL,
        family_id CHAR(32) NOT NULL,
        expires_at DATETIME NOT NULL,
        revoked_at DATETIME NULL DEFAULT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        user_agent VARCHAR(200) NULL,
        INDEX idx_rt_user (user_id),
        INDEX idx_rt_family (family_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    "ALTER TABLE users ADD COLUMN google_sub VARCHAR(64) NULL DEFAULT NULL",
    "CREATE UNIQUE INDEX uq_users_google_sub ON users (google_sub)",
    "ALTER TABLE users ADD COLUMN auth_provider VARCHAR(20) NOT NULL DEFAULT 'password'",
    """CREATE TABLE IF NOT EXISTS user_goals (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        name VARCHAR(60) NOT NULL,
        icon VARCHAR(16) NULL,
        target DECIMAL(14,2) DEFAULT 0,
        saved DECIMAL(14,2) DEFAULT 0,
        color VARCHAR(40) NULL,
        sort_order INT DEFAULT 0,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        INDEX idx_goals_user (user_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS user_notifications (
        user_id INT NOT NULL,
        notif_id VARCHAR(80) NOT NULL,
        payload TEXT NOT NULL,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, notif_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS chat_conversations (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        title VARCHAR(120) NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        INDEX idx_conv_user (user_id, updated_at),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS chat_messages (
        id INT AUTO_INCREMENT PRIMARY KEY,
        conversation_id INT NOT NULL,
        role VARCHAR(12) NOT NULL,
        content MEDIUMTEXT NOT NULL,
        file_name VARCHAR(120) NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_msg_conv (conversation_id, id),
        FOREIGN KEY (conversation_id) REFERENCES chat_conversations(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS category_rules (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        pattern VARCHAR(120) NOT NULL,
        category VARCHAR(60) NOT NULL,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        UNIQUE KEY uq_rule (user_id, pattern),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS networth_snapshots (
        user_id INT NOT NULL,
        snapshot_date DATE NOT NULL,
        total_assets DECIMAL(18,2) DEFAULT 0,
        total_liabilities DECIMAL(18,2) DEFAULT 0,
        net_worth DECIMAL(18,2) DEFAULT 0,
        PRIMARY KEY (user_id, snapshot_date),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS ai_usage (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NULL,
        model VARCHAR(80) NULL,
        prompt_tokens INT DEFAULT 0,
        completion_tokens INT DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_usage_user (user_id, created_at)
    )""",
    "CREATE INDEX idx_stmt_user_time ON user_statements (user_id, uploaded_at)",
]


FEATURES_2026_12 = [
    "ALTER TABLE user_goals ADD COLUMN target_date DATE NULL DEFAULT NULL",
    """CREATE TABLE IF NOT EXISTS households (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(60) NOT NULL,
        owner_id INT NOT NULL,
        invite_code VARCHAR(12) NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uq_household_invite (invite_code),
        FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS household_members (
        household_id INT NOT NULL,
        user_id INT NOT NULL,
        role VARCHAR(12) NOT NULL DEFAULT 'member',
        joined_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (household_id, user_id),
        UNIQUE KEY uq_member_user (user_id),
        FOREIGN KEY (household_id) REFERENCES households(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS household_budgets (
        household_id INT NOT NULL,
        category VARCHAR(100) NOT NULL,
        amount DECIMAL(12,2) NOT NULL DEFAULT 0,
        PRIMARY KEY (household_id, category),
        FOREIGN KEY (household_id) REFERENCES households(id) ON DELETE CASCADE
    )""",
    "ALTER TABLE users ADD COLUMN totp_secret VARCHAR(255) NULL DEFAULT NULL",
    "ALTER TABLE users ADD COLUMN totp_enabled TINYINT(1) NOT NULL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN totp_recovery TEXT NULL",
    """CREATE TABLE IF NOT EXISTS user_settings (
        user_id INT PRIMARY KEY,
        weekly_summary TINYINT(1) NOT NULL DEFAULT 0,
        last_weekly_sent DATETIME NULL DEFAULT NULL,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
]


FEATURES_2027_01 = [
    "ALTER TABLE users ADD COLUMN referral_code VARCHAR(12) NULL DEFAULT NULL",
    "CREATE UNIQUE INDEX uq_users_referral_code ON users (referral_code)",
    "ALTER TABLE users ADD COLUMN referred_by INT NULL DEFAULT NULL",
    "ALTER TABLE users ADD COLUMN referral_rewarded TINYINT(1) NOT NULL DEFAULT 0",
    "ALTER TABLE user_settings ADD COLUMN streak_freezes INT NOT NULL DEFAULT 0",
    """CREATE TABLE IF NOT EXISTS user_challenges (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        group_id CHAR(16) NULL,
        household_id INT NULL,
        template VARCHAR(40) NOT NULL,
        title VARCHAR(120) NOT NULL,
        rule_json TEXT NOT NULL,
        saving DECIMAL(12,2) NOT NULL DEFAULT 0,
        start_date DATE NOT NULL,
        end_date DATE NOT NULL,
        status VARCHAR(12) NOT NULL DEFAULT 'active',
        self_reported TINYINT(1) NOT NULL DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        resolved_at DATETIME NULL DEFAULT NULL,
        INDEX idx_ch_user (user_id, status),
        INDEX idx_ch_group (group_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
]


FEATURES_2027_02 = [
    # Phone notifications
    """CREATE TABLE IF NOT EXISTS push_subscriptions (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        endpoint_hash CHAR(64) NOT NULL,
        endpoint TEXT NOT NULL,
        p256dh VARCHAR(255) NOT NULL,
        auth VARCHAR(255) NOT NULL,
        user_agent VARCHAR(200) NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uq_push_endpoint (endpoint_hash),
        INDEX idx_push_user (user_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS push_log (
        user_id INT NOT NULL,
        push_key VARCHAR(120) NOT NULL,
        sent_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, push_key),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    # Fresh data: SMS, receipts, manual entries, email import
    """CREATE TABLE IF NOT EXISTS manual_transactions (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        txn_date DATE NOT NULL,
        description VARCHAR(200) NOT NULL,
        amount DECIMAL(14,2) NOT NULL,
        category VARCHAR(60) NOT NULL DEFAULT 'Others',
        source VARCHAR(12) NOT NULL DEFAULT 'manual',
        fingerprint CHAR(40) NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY uq_manual_fp (user_id, fingerprint),
        INDEX idx_manual_user (user_id, txn_date),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS import_log (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        source VARCHAR(12) NOT NULL,
        status VARCHAR(12) NOT NULL,
        detail VARCHAR(255) NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_import_user (user_id, created_at),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    "ALTER TABLE users ADD COLUMN import_token VARCHAR(16) NULL DEFAULT NULL",
    "CREATE UNIQUE INDEX uq_users_import_token ON users (import_token)",
    "ALTER TABLE user_statements ADD COLUMN source VARCHAR(12) NOT NULL DEFAULT 'upload'",
    # Finace Score history
    """CREATE TABLE IF NOT EXISTS finace_scores (
        user_id INT NOT NULL,
        month CHAR(7) NOT NULL,
        score INT NOT NULL,
        components_json TEXT NOT NULL,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, month),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    # Tax helper, credit cards, splits
    """CREATE TABLE IF NOT EXISTS tax_profiles (
        user_id INT NOT NULL,
        fy CHAR(7) NOT NULL,
        data_json TEXT NOT NULL,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, fy),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS user_cards (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        name VARCHAR(60) NOT NULL,
        last4 CHAR(4) NULL,
        statement_day TINYINT NOT NULL,
        due_day TINYINT NOT NULL,
        card_limit DECIMAL(12,2) NOT NULL DEFAULT 0,
        current_due DECIMAL(12,2) NOT NULL DEFAULT 0,
        min_due DECIMAL(12,2) NOT NULL DEFAULT 0,
        paid_for_cycle CHAR(7) NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_cards_user (user_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS splits (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        title VARCHAR(80) NOT NULL,
        total DECIMAL(12,2) NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_splits_user (user_id, created_at),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS split_shares (
        id INT AUTO_INCREMENT PRIMARY KEY,
        split_id INT NOT NULL,
        name VARCHAR(60) NOT NULL,
        amount DECIMAL(12,2) NOT NULL,
        is_me TINYINT(1) NOT NULL DEFAULT 0,
        settled_at DATETIME NULL DEFAULT NULL,
        FOREIGN KEY (split_id) REFERENCES splits(id) ON DELETE CASCADE
    )""",
    "ALTER TABLE users ADD COLUMN upi_id VARCHAR(60) NULL DEFAULT NULL",
    "ALTER TABLE users ADD COLUMN language VARCHAR(5) NOT NULL DEFAULT 'en'",
    "ALTER TABLE user_settings ADD COLUMN advance_tax_reminders TINYINT(1) NOT NULL DEFAULT 0",
    # Admin metrics and account activity
    "ALTER TABLE users ADD COLUMN is_admin TINYINT(1) NOT NULL DEFAULT 0",
    """CREATE TABLE IF NOT EXISTS user_activity (
        user_id INT NOT NULL,
        day DATE NOT NULL,
        PRIMARY KEY (user_id, day),
        INDEX idx_activity_day (day),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS user_events (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NULL,
        event VARCHAR(40) NOT NULL,
        meta VARCHAR(200) NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_events_event (event, created_at),
        INDEX idx_events_user (user_id, created_at)
    )""",
    "ALTER TABLE refresh_tokens ADD COLUMN last_used_at DATETIME NULL DEFAULT NULL",
    "ALTER TABLE refresh_tokens ADD COLUMN ip VARCHAR(45) NULL DEFAULT NULL",
]


SECURITY_2027_03 = [
    # Sign-in codes are stored as keyed hashes; old plain codes are retired.
    "ALTER TABLE otp_tokens MODIFY otp VARCHAR(64) NOT NULL",
    "ALTER TABLE otp_tokens ADD COLUMN attempts INT NOT NULL DEFAULT 0",
    "UPDATE otp_tokens SET used=1 WHERE used=0",
    # An authenticator code can be used only once.
    "ALTER TABLE users ADD COLUMN totp_last_step BIGINT NULL DEFAULT NULL",
    # Privacy-notice consent (DPDP Act): when, and which version.
    "ALTER TABLE users ADD COLUMN consent_at DATETIME NULL DEFAULT NULL",
    "ALTER TABLE users ADD COLUMN privacy_version VARCHAR(20) NULL DEFAULT NULL",
    """CREATE TABLE IF NOT EXISTS email_change_requests (
        user_id INT PRIMARY KEY,
        new_email VARCHAR(180) NOT NULL,
        code_hash CHAR(64) NOT NULL,
        expires_at DATETIME NOT NULL,
        attempts INT NOT NULL DEFAULT 0,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    # Chat titles are encrypted too, which makes them longer.
    "ALTER TABLE chat_conversations MODIFY title VARCHAR(600) NOT NULL",
    "CREATE INDEX idx_events_created ON user_events (created_at)",
]


PHONE_2027_04 = [
    # Bank SMS and the phone app: which bank and account, the balance after,
    # the bank's reference and the exact time (to spot the same payment twice).
    "ALTER TABLE manual_transactions ADD COLUMN bank VARCHAR(60) NULL DEFAULT NULL",
    "ALTER TABLE manual_transactions ADD COLUMN account_mask VARCHAR(12) NULL DEFAULT NULL",
    "ALTER TABLE manual_transactions ADD COLUMN balance DECIMAL(14,2) NULL DEFAULT NULL",
    "ALTER TABLE manual_transactions ADD COLUMN ref VARCHAR(80) NULL DEFAULT NULL",
    "ALTER TABLE manual_transactions ADD COLUMN txn_at DATETIME NULL DEFAULT NULL",
    "CREATE INDEX idx_manual_amount_time ON manual_transactions (user_id, amount, txn_at)",
    """CREATE TABLE IF NOT EXISTS phone_devices (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        name VARCHAR(60) NOT NULL,
        token_hash CHAR(64) NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        last_seen_at DATETIME NULL DEFAULT NULL,
        UNIQUE KEY uq_phone_token (token_hash),
        INDEX idx_phone_user (user_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS phone_link_codes (
        code_hash CHAR(64) PRIMARY KEY,
        user_id INT NOT NULL,
        expires_at DATETIME NOT NULL,
        INDEX idx_phone_code_user (user_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
]


STATEMENT_PERIODS_2027_05 = [
    # The first and last transaction day on each statement, so "latest" means
    # the newest dates, not the newest upload. insights.backfill_statement_periods()
    # fills these in for statements saved earlier.
    "ALTER TABLE user_statements ADD COLUMN period_start DATE NULL DEFAULT NULL",
    "ALTER TABLE user_statements ADD COLUMN period_end DATE NULL DEFAULT NULL",
    "CREATE INDEX idx_stmt_user_period ON user_statements (user_id, period_end)",
]


FREEZE_DATES_2027_06 = [
    # The day each streak freeze was earned, so it protects days after that, not old ones.
    "ALTER TABLE user_settings ADD COLUMN freeze_dates VARCHAR(600) NOT NULL DEFAULT ''",
    "UPDATE user_settings SET freeze_dates=TRIM(BOTH ',' FROM REPEAT(CONCAT(CURDATE(), ','), streak_freezes)) "
    "WHERE streak_freezes > 0 AND freeze_dates=''",
]


# 0: nobody depends on this person's income, so missing life cover costs no points.
LIFE_COVER_2027_07 = ["ALTER TABLE user_profiles ADD COLUMN needs_life_cover TINYINT(1) NOT NULL DEFAULT 1"]


ALERTS_AND_PASSKEYS_2027_08 = [
    """CREATE TABLE IF NOT EXISTS user_trials (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        name VARCHAR(60) NOT NULL,
        ends_on DATE NOT NULL,
        price DECIMAL(10,2) NOT NULL DEFAULT 0,
        cycle VARCHAR(8) NOT NULL DEFAULT 'month',
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_trial_user (user_id, ends_on),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    # Which column is which in a bank's table, once the person has said so.
    """CREATE TABLE IF NOT EXISTS statement_layouts (
        user_id INT NOT NULL,
        signature CHAR(40) NOT NULL,
        columns_json VARCHAR(400) NOT NULL,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, signature),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    # Only counts, per day: no person, file or amount.
    """CREATE TABLE IF NOT EXISTS parse_stats (
        day DATE NOT NULL,
        bank VARCHAR(40) NOT NULL,
        kind VARCHAR(8) NOT NULL,
        outcome VARCHAR(12) NOT NULL,
        n INT NOT NULL DEFAULT 0,
        PRIMARY KEY (day, bank, kind, outcome)
    )""",
    # A statement being read in the background. The result is encrypted and
    # deleted when the page has fetched it (or after an hour).
    """CREATE TABLE IF NOT EXISTS statement_jobs (
        id CHAR(32) PRIMARY KEY,
        user_id INT NOT NULL,
        state VARCHAR(10) NOT NULL DEFAULT 'waiting',
        pages_done INT NOT NULL DEFAULT 0,
        pages INT NOT NULL DEFAULT 0,
        result MEDIUMTEXT NULL,
        fetched TINYINT(1) NOT NULL DEFAULT 0,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL,
        INDEX idx_job_user (user_id, state),
        INDEX idx_job_age (created_at),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS user_passkeys (
        id INT AUTO_INCREMENT PRIMARY KEY,
        user_id INT NOT NULL,
        credential_hash CHAR(64) NOT NULL,
        credential_id VARCHAR(1400) NOT NULL,
        public_key VARCHAR(1400) NOT NULL,
        sign_count BIGINT NOT NULL DEFAULT 0,
        name VARCHAR(60) NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        last_used_at DATETIME NULL DEFAULT NULL,
        UNIQUE KEY uq_passkey (credential_hash),
        INDEX idx_passkey_user (user_id),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    # One-time questions the browser has to sign. user_id is set while adding a passkey.
    """CREATE TABLE IF NOT EXISTS passkey_challenges (
        challenge_hash CHAR(64) PRIMARY KEY,
        user_id INT NULL,
        expires_at DATETIME NOT NULL,
        INDEX idx_passkey_challenge_age (expires_at),
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )""",
    "ALTER TABLE user_settings ADD COLUMN last_checkin DATE NULL DEFAULT NULL",
    # May the phone app show how much is left (its notifications and widget)?
    "ALTER TABLE user_settings ADD COLUMN phone_amounts TINYINT(1) NOT NULL DEFAULT 1",
]


# Saved payments keep being recognised after the key moved from SHA-1 to SHA-256
# (imports.payment_key): each key is made again from the row's own details.
# Entries typed on the website (manual, receipt) have a random part in their key
# and are never looked up later, so they stay as they are. IGNORE: if two rows
# would get one key, the second keeps its old one. Running it twice is safe.
def _new_payment_key(basis: str, rows: str) -> str:
    return f"UPDATE IGNORE manual_transactions SET fingerprint = LEFT(SHA2({basis}, 256), 40) WHERE {rows}"


PAYMENT_KEYS_2027_09 = [
    _new_payment_key("CONCAT(user_id, '|', ref)", "ref IS NOT NULL AND source NOT IN ('manual', 'receipt')"),
    _new_payment_key("CONCAT(user_id, '|', DATE_FORMAT(txn_date, '%Y-%m-%d'), '|', amount, '|', LEFT(LOWER(description), 60))",
                     "ref IS NULL AND source NOT IN ('manual', 'receipt', 'phone_sms', 'phone_alert')"),
    _new_payment_key("CONCAT(user_id, '|phone|', COALESCE(bank, ''), '|', COALESCE(account_mask, ''), '|', amount, '|', "
                     "DATE_FORMAT(txn_at, '%Y%m%d%H%i'))",
                     "ref IS NULL AND txn_at IS NOT NULL AND source IN ('phone_sms', 'phone_alert')"),
]


def _networth_tables() -> list[str]:
    from .networth import _TABLES  # local import: networth imports db too
    return list(_TABLES) + [
        "ALTER TABLE assets_liabilities ADD COLUMN linked_liab_id INT DEFAULT NULL",
        "ALTER TABLE nw_loan ADD COLUMN asset_entry_id INT DEFAULT NULL",
    ]


def migrations() -> list[tuple[int, str, list[str]]]:
    return [
        (1, "baseline schema", BASELINE + _networth_tables()),
        (2, "sessions, sync, chat history, insights, AI usage", FEATURES_2026_11),
        (3, "goal dates, households, two-factor sign-in, user settings", FEATURES_2026_12),
        (4, "invites, streak freezes, challenges", FEATURES_2027_01),
        (5, "push, imports, score, tax, cards, splits, admin, activity", FEATURES_2027_02),
        (6, "security: hashed codes, 2FA replay guard, email change, consent, encrypted chats", SECURITY_2027_03),
        (7, "phone app: bank, account and balance on SMS rows, linked phones", PHONE_2027_04),
        (8, "statements ordered by the dates they cover", STATEMENT_PERIODS_2027_05),
        (9, "the day each streak freeze was earned", FREEZE_DATES_2027_06),
        (10, "who needs life cover", LIFE_COVER_2027_07),
        (11, "trials, statement layouts and background reading, passkeys, daily check-in", ALERTS_AND_PASSKEYS_2027_08),
        (12, "payment keys use SHA-256", PAYMENT_KEYS_2027_09),
    ]


def _execute(cursor, sql: str) -> None:
    try:
        cursor.execute(sql)
    except mysql.connector.Error as exc:
        if getattr(exc, "errno", None) not in TOLERATED_ERRORS:
            raise


def run() -> int:
    """Apply pending migrations; returns the current schema version."""
    with db.connection() as conn:
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT GET_LOCK('finace_migrations', 60) AS got")
            if not (cursor.fetchone() or {}).get("got"):
                raise RuntimeError("Timed out waiting for the migration lock.")
            try:
                cursor.execute(
                    """CREATE TABLE IF NOT EXISTS schema_migrations (
                        version INT PRIMARY KEY,
                        name VARCHAR(200) NOT NULL,
                        applied_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )"""
                )
                cursor.execute("SELECT version FROM schema_migrations")
                applied = {row["version"] for row in cursor.fetchall()}
                current = max(applied, default=0)
                for version, name, statements in migrations():
                    if version in applied:
                        continue
                    for sql in statements:
                        _execute(cursor, sql)
                    cursor.execute(
                        "INSERT INTO schema_migrations (version, name) VALUES (%s, %s)",
                        (version, name),
                    )
                    conn.commit()
                    current = version
                    logger.info("Applied migration %s: %s", version, name)
                return current
            finally:
                cursor.execute("SELECT RELEASE_LOCK('finace_migrations')")
                cursor.fetchall()
        finally:
            cursor.close()


def current_version() -> int:
    try:
        rows = db.execute("SELECT MAX(version) AS v FROM schema_migrations", fetch=True)
        return int(rows[0]["v"] or 0)
    except Exception:
        return 0
