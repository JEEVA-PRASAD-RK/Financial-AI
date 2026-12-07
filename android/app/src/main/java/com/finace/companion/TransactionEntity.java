
package com.finace.companion;

import androidx.room.Entity;
import androidx.room.PrimaryKey;
import androidx.room.Index;

@Entity(
        tableName = "transactions",
        indices = {
                @Index(value = {"deduplicationKey"}, unique = true)
        }
)
public class TransactionEntity {

    @PrimaryKey(autoGenerate = true)
    public int id;

    public double amount;

    public String type;

    public String accountLast4;

    public String reference;

    public String counterparty;

    public String sourcePackage;

    public String deduplicationKey;

    public long timestamp;

    public boolean synced;

    public TransactionEntity(
            double amount,
            String type,
            String accountLast4,
            String reference,
            String counterparty,
            String sourcePackage,
            String deduplicationKey,
            long timestamp
    ) {
        this.amount = amount;
        this.type = type;
        this.accountLast4 = accountLast4;
        this.reference = reference;
        this.counterparty = counterparty;
        this.sourcePackage = sourcePackage;
        this.deduplicationKey = deduplicationKey;
        this.timestamp = timestamp;
        this.synced = false;
    }
}
