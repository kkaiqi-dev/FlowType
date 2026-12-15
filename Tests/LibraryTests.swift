import Foundation
import SQLite3

@main
struct LibraryTests {
    static func main() throws {
        let files = FileManager.default
        let root = files.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try files.createDirectory(at: root, withIntermediateDirectories: false)
        defer { try? files.removeItem(at: root) }
        let file = root.appendingPathComponent("测试 library.sqlite3")
        let store = LibraryStore(url: file)
        func records(_ term: String = "", _ filter: String = "all",
                     _ limit: Int = 20, _ offset: Int = 0) throws -> [DictationRecord] {
            try store.records(query: term, filter: filter, limit: limit, offset: offset)
        }
        let empty = try store.summary()
        let missing = try records()
        precondition(empty.count == 0 && empty.daily.isEmpty && empty.medianMS == nil)
        precondition(empty.audioMS == 0 && empty.charactersPerMinute == nil)
        precondition(missing.isEmpty && !files.fileExists(atPath: file.path))

        var writer: OpaquePointer?
        precondition(sqlite3_open(file.path, &writer) == SQLITE_OK)
        defer { sqlite3_close(writer) }
        func execute(_ sql: String) {
            let code = sqlite3_exec(writer, sql, nil, nil, nil)
            precondition(code == SQLITE_OK, String(cString: sqlite3_errmsg(writer)))
        }
        let blank = try store.summary()
        precondition(blank.count == 0)
        execute("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE history (
              id TEXT PRIMARY KEY, created REAL NOT NULL, raw TEXT NOT NULL, output TEXT NOT NULL,
              final TEXT, mode TEXT NOT NULL, status TEXT NOT NULL,
              asr_ms INTEGER NOT NULL, total_ms INTEGER NOT NULL);
            CREATE INDEX by_time ON history(created DESC);
            """)
        let calendar = Calendar.current
        // Includes the European spring DST change. Use calendar arithmetic throughout.
        let now = calendar.date(from: DateComponents(year: 2026, month: 3, day: 30, hour: 13))!
        func ago(_ days: Int) -> Date { calendar.date(byAdding: .day, value: -days, to: now)! }
        func time(_ days: Int) -> Double { ago(days).timeIntervalSince1970 }
        execute("INSERT INTO history VALUES ('legacy',\(time(210)),'老','旧',NULL,'dictate','offline',30,90)")
        let legacy = try records()
        precondition(legacy.count == 1 && legacy[0].totalMS == nil)
        execute("""
            ALTER TABLE history ADD COLUMN ax_confirmed INTEGER NOT NULL DEFAULT 0;
            INSERT INTO history VALUES
              ('a',\(time(0)),'原稿','FlowType','改写👩‍💻','dictate','ok',120,650,1),
              ('b',\(time(0)),'翻译','100%_Z',NULL,'translate','ok',110,400,1),
              ('c',\(time(1)),'中文','当日','当日','dictate','offline',300,210,0),
              ('d',\(time(2)),'问句','问句？',NULL,'dictate','error',100,1,0),
              ('e',\(time(3)),'不显示','',NULL,'dictate','duplicate',10,2555,1),
              ('f',\(time(4)),'空白','　 ',NULL,'dictate','offline',60,250,1);
            """)
        let all = try records()
        precondition(all.map(\.id) == ["b", "a", "c", "d", "legacy"])
        precondition(all[1].asrMS == 120 && all[1].totalMS == 650 && all[2].totalMS == nil)
        precondition(all[1].final == "改写👩‍💻" && all[1].created == now && all[2].final == nil)
        let page1 = try records("", "all", 2, 0)
        let page2 = try records("", "all", 3, 2)
        precondition((page1 + page2).map(\.id) == all.map(\.id))
        let queries = [("原稿", "all", ["a"]), ("flowtype", "all", ["a"]),
                       ("改写", "edited", ["a"]), ("", "edited", ["a"]),
                       ("", "dictate", ["a", "c", "d", "legacy"]), ("", "translate", ["b"]),
                       ("%_", "all", ["b"]), ("' OR 1=1 --", "all", []), ("问句", "translate", [])]
        for (term, filter, ids) in queries {
            let found = try records(term, filter)
            precondition(found.map(\.id) == ids)
        }

        let stats = try store.summary(now: now)
        precondition(stats.count == 5 && stats.edited == 1 && stats.activeDays == 4)
        precondition(stats.audioMS == 0 && stats.charactersPerMinute == nil)
        precondition(stats.characters == "改写👩‍💻100%_Z当日问句？旧".count)
        precondition(stats.currentStreak == 3 && stats.longestStreak == 3 && stats.medianMS == 525)
        precondition(stats.daily[calendar.startOfDay(for: now)] == 2)
        precondition(stats.daily[calendar.startOfDay(for: ago(210))] == 1)
        let next = try store.summary(now: ago(-1))
        let missed = try store.summary(now: ago(-2))
        precondition(next.currentStreak == 3 && missed.currentStreak == 0 && missed.longestStreak == 3)

        execute("""
            ALTER TABLE history ADD COLUMN audio_ms INTEGER;
            UPDATE history SET audio_ms = CASE id WHEN 'a' THEN 1000 WHEN 'b' THEN 3000
                WHEN 'c' THEN 0 WHEN 'd' THEN -1 WHEN 'e' THEN 2000 ELSE NULL END;
            """)
        let measured = try store.summary(now: now)
        // Two raw characters each in rows a and b, regardless of edits or translation.
        precondition(measured.audioMS == 4000 && measured.charactersPerMinute == 60)
        precondition(measured.characters == stats.characters && measured.medianMS == stats.medianMS)

        // A live writer must not block readers or expose uncommitted changes.
        execute("BEGIN IMMEDIATE; DELETE FROM history;")
        let snapshot = try records()
        precondition(snapshot.count == 5)
        execute("COMMIT; BEGIN;")
        for i in 0..<101 {
            execute("""
                INSERT INTO history VALUES ('r\(i)',\(time(0) - Double(i)),'文','文',NULL,
                'dictate','offline',20,\(i == 100 ? 1 : 100 + 2 * i),1,NULL)
                """)
        }
        execute("COMMIT;")
        let capped = try store.summary(now: now)
        precondition(capped.medianMS == 199 && capped.count == 101)
        precondition(capped.audioMS == 0 && capped.charactersPerMinute == nil)
        execute("DELETE FROM history")
        execute("""
            INSERT INTO history (id,created,raw,output,mode,status,asr_ms,total_ms)
            VALUES ('solo',\(time(0)),'x','x','dictate','ok',1,1);
            """)
        // A writer kept -shm alive above. The real library is checkpointed with no sidecars.
        execute("PRAGMA wal_checkpoint(TRUNCATE)")
        sqlite3_close(writer)
        writer = nil
        for sidecar in ["-wal", "-shm"] {
            try? files.removeItem(atPath: file.path + sidecar)
            precondition(!files.fileExists(atPath: file.path + sidecar))
        }
        let detached = try records()
        let detachedSummary = try store.summary(now: now)
        precondition(detached.count == 1 && detachedSummary.count == 1)

        precondition(sqlite3_open(file.path, &writer) == SQLITE_OK)
        execute("DELETE FROM history")
        let cleared = try store.summary(now: now)
        precondition(cleared.count == 0 && cleared.currentStreak == 0 && cleared.medianMS == nil)
        print("PASS read-only history, WAL without a writer, search, pagination, streaks, AX median and measured dictation rate")
    }
}
