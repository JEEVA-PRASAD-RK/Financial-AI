
package com.finace.companion;

import androidx.room.Dao;
import androidx.room.Insert;
import androidx.room.Query;
import androidx.room.OnConflictStrategy;

import java.util.List;

@Dao
public interface TransactionDao {

    @Insert(onConflict = OnConflictStrategy.IGNORE)
    long insert(TransactionEntity transaction);

    @Query("SELECT * FROM transactions ORDER BY timestamp DESC")
    List<TransactionEntity> getAllTransactions();

    @Query("SELECT * FROM transactions WHERE synced = 0 ORDER BY timestamp ASC")
    List<TransactionEntity> getPendingTransactions();

    @Query("UPDATE transactions SET synced = 1 WHERE id = :transactionId")
    void markAsSynced(int transactionId);

    /** The same amount seen by another source (SMS or app) around the same time. */
    @Query("SELECT COUNT(*) FROM transactions WHERE amount = :amount AND type = :type AND sourcePackage != :source "
            + "AND timestamp BETWEEN :from AND :to")
    int countFromOthers(double amount, String type, String source, long from, long to);

    @Query("SELECT COUNT(*) FROM transactions")
    int getTransactionCount();

    @Query("SELECT COUNT(*) FROM transactions WHERE synced = 0")
    int getPendingCount();

    @Query("DELETE FROM transactions WHERE synced = 1 AND timestamp < :before")
    void deleteSyncedBefore(long before);

    @Query("DELETE FROM transactions")
    void deleteAll();
}
