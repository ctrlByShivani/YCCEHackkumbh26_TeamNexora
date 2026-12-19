package ai.anuvad.app.data

import android.content.Context
import androidx.datastore.preferences.core.*
import androidx.datastore.preferences.preferencesDataStore
import androidx.room.*
import kotlinx.coroutines.flow.*

private val Context.preferences by preferencesDataStore("preferences")
data class Preferences(val onboarded: Boolean = false, val language: String = "mr-IN", val theme: String = "system", val saveHistory: Boolean = false, val engineering: Boolean = false, val backend: String = "", val speaker: Boolean = true, val voiceLock: Boolean = false, val isolationMode: String = "balanced", val sensitivity: String = "0", val noiseMode: String = "standard", val level: String = "secondary")
class PreferenceStore(private val context: Context) {
    val state = context.preferences.data.map { p -> Preferences(p[booleanPreferencesKey("onboarded")] ?: false, p[stringPreferencesKey("language")] ?: "mr-IN", p[stringPreferencesKey("theme")] ?: "system", p[booleanPreferencesKey("history")] ?: false, p[booleanPreferencesKey("engineering")] ?: false, p[stringPreferencesKey("backend")] ?: ai.anuvad.app.BuildConfig.BACKEND_URL, p[booleanPreferencesKey("speaker")] ?: true,p[booleanPreferencesKey("voicelock")] ?: false,p[stringPreferencesKey("isolationMode")] ?: "balanced",p[stringPreferencesKey("sensitivity")] ?: "0",p[stringPreferencesKey("noiseMode")] ?: "standard",p[stringPreferencesKey("level")] ?: "secondary") }
    suspend fun set(key: String, value: String) { context.preferences.edit { it[stringPreferencesKey(key)] = value } }
    suspend fun set(key: String, value: Boolean) { context.preferences.edit { it[booleanPreferencesKey(key)] = value } }
}
@Entity(tableName = "sessions")
data class SavedSession(@PrimaryKey val id: String, val title: String, val subject: String, val language: String, val date: Long, val duration: Long, val transcript: String, val metrics: String)
@Dao interface SessionDao {
    @Query("SELECT * FROM sessions ORDER BY date DESC") fun observe(): Flow<List<SavedSession>>
    @Insert(onConflict = OnConflictStrategy.REPLACE) suspend fun save(session: SavedSession)
    @Query("DELETE FROM sessions WHERE id = :id") suspend fun delete(id: String)
    @Query("DELETE FROM sessions") suspend fun clear()
}
@Database(entities = [SavedSession::class], version = 1, exportSchema = false)
abstract class HistoryDatabase : RoomDatabase() { abstract fun sessions(): SessionDao }
