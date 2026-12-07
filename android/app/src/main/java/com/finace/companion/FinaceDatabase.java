
package com.finace.companion;

import android.content.Context;

import androidx.room.Database;
import androidx.room.Room;
import androidx.room.RoomDatabase;

@Database(
        entities = {TransactionEntity.class},
        version = 1,
        exportSchema = false
)
public abstract class FinaceDatabase extends RoomDatabase {

    private static volatile FinaceDatabase INSTANCE;

    public abstract TransactionDao transactionDao();

    public static FinaceDatabase getDatabase(Context context) {

        if (INSTANCE == null) {
            synchronized (FinaceDatabase.class) {

                if (INSTANCE == null) {
                    INSTANCE = Room.databaseBuilder(
                            context.getApplicationContext(),
                            FinaceDatabase.class,
                            "finace_transactions.db"
                    ).build();
                }
            }
        }

        return INSTANCE;
    }
}
