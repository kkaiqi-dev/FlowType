import Foundation
import SQLite3

struct DictationRecord: Identifiable, Sendable {
    let id: String
    let created: Date
    let raw, output: String
    let final: String?
    let mode, status: String
    let asrMS: Int
    let totalMS: Int?
}

struct DictationSummary: Sendable {
    let characters, count, activeDays, currentStreak, longestStreak: Int
    let daily: [Date: Int]
    let edited: Int
    let medianMS: Int?
    let audioMS: Int
    let charactersPerMinute: Int?

    init(characters: Int = 0, count: Int = 0, activeDays: Int = 0,
         currentStreak: Int = 0, longestStreak: Int = 0, daily: [Date: Int] = [:],
         edited: Int = 0, medianMS: Int? = nil, audioMS: Int = 0, charactersPerMinute: Int? = nil) {
        self.characters = characters
        self.count = count
        self.activeDays = activeDays
        self.currentStreak = currentStreak
        self.longestStreak = longestStreak
        self.daily = daily
        self.edited = edited
        self.medianMS = medianMS
        self.audioMS = audioMS
        self.charactersPerMinute = charactersPerMinute
    }
}

/// One short-lived, read-only connection per operation. Live WAL commits are visible
/// without requiring the Python service to be running or creating a missing library.
struct LibraryStore: Sendable {
    private let url: URL

    init(url: URL = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent(".config/flowtype/history.sqlite3")) {
        self.url = url
    }

    private static let visible = "trim(output, char(9,10,13,32,12288))<>''"
    private static let changed = "final<>output AND trim(final, char(9,10,13,32,12288))<>''"

    func records(query: String, filter: String, limit: Int, offset: Int) throws -> [DictationRecord] {
        guard limit > 0 else { return [] }
        let term = query.trimmingCharacters(in: .whitespacesAndNewlines)
        let predicate: String
        switch filter {
        case "dictate": predicate = "mode='dictate'"
        case "translate": predicate = "mode='translate'"
        case "edited": predicate = Self.changed
        default: predicate = "1"
        }
        return try read(empty: []) { db, measured, _ in
            // instr treats %, _, quotes and backslashes as literal search text.
            let sql = """
                SELECT id,created,raw,output,CASE WHEN \(Self.changed) THEN final END,
                       mode,status,asr_ms,\(measured)
                FROM history WHERE \(Self.visible) AND \(predicate)
                AND (?1='' OR instr(lower(output),lower(?1)) OR instr(lower(raw),lower(?1))
                           OR instr(lower(final),lower(?1)))
                ORDER BY created DESC, id DESC LIMIT ?2 OFFSET ?3
                """
            var result: [DictationRecord] = []
            try select(db, sql, bind: { stmt in
                let transient = unsafeBitCast(-1, to: sqlite3_destructor_type.self)
                try check(sqlite3_bind_text(stmt, 1, term, Int32(term.utf8.count), transient))
                try check(sqlite3_bind_int64(stmt, 2, Int64(limit)))
                try check(sqlite3_bind_int64(stmt, 3, Int64(max(offset, 0))))
            }) { row in
                result.append(DictationRecord(
                    id: text(row, 0) ?? "", created: Date(timeIntervalSince1970: sqlite3_column_double(row, 1)),
                    raw: text(row, 2) ?? "", output: text(row, 3) ?? "", final: text(row, 4),
                    mode: text(row, 5) ?? "", status: text(row, 6) ?? "",
                    asrMS: Int(sqlite3_column_int64(row, 7)), totalMS: milliseconds(row, 8)
                ))
            }
            return result
        }
    }

    func summary(now: Date = Date()) throws -> DictationSummary {
        try read(empty: DictationSummary()) { db, measured, duration in
            let calendar = Calendar.current
            var daily: [Date: Int] = [:]
            var count = 0, characters = 0, edited = 0
            var audioMS = 0, spokenCharacters = 0
            var timings: [Int] = []
            var day = calendar.startOfDay(for: now)
            let sql = """
                SELECT created,CASE WHEN \(Self.changed) THEN final ELSE output END,
                       \(Self.changed),\(measured),\(duration),raw
                FROM history WHERE \(Self.visible) AND created<=?
                ORDER BY created DESC, id DESC
                """
            try select(db, sql, bind: { stmt in
                try check(sqlite3_bind_double(stmt, 1, now.timeIntervalSince1970))
            }) { row in
                let date = Date(timeIntervalSince1970: sqlite3_column_double(row, 0))
                // Rows arrive newest first. Only compute local midnight on day boundaries.
                if date < day { day = calendar.startOfDay(for: date) }
                daily[day, default: 0] += 1
                count += 1
                characters += text(row, 1)?.count ?? 0
                edited += Int(sqlite3_column_int(row, 2))
                if timings.count < 100, let ms = milliseconds(row, 3) { timings.append(ms) }
                // Weight by actual microphone time. Edits and translations can
                // change the output length independently of speaking speed.
                if sqlite3_column_type(row, 4) == SQLITE_INTEGER, let ms = milliseconds(row, 4),
                   ms > 0, ms <= Int.max - audioMS {
                    audioMS += ms
                    spokenCharacters += text(row, 5)?.count ?? 0
                }
            }

            var previous: Date?
            var run = 0, longest = 0
            for date in daily.keys.sorted() {
                if let previous, calendar.dateComponents([.day], from: previous, to: date).day == 1 {
                    run += 1
                } else {
                    run = 1
                }
                longest = max(longest, run)
                previous = date
            }
            // A streak ending yesterday is still active until today ends.
            if let previous, let yesterday = calendar.date(byAdding: .day, value: -1, to: now),
               previous < calendar.startOfDay(for: yesterday) { run = 0 }
            timings.sort()
            var median: Int?
            if !timings.isEmpty {
                let low = timings[(timings.count - 1) / 2], high = timings[timings.count / 2]
                median = high - (high - low) / 2
            }
            let rate = audioMS > 0 ? Int((Double(spokenCharacters) * 60_000 / Double(audioMS)).rounded()) : nil
            return DictationSummary(characters: characters, count: count, activeDays: daily.count,
                                    currentStreak: run, longestStreak: longest, daily: daily,
                                    edited: edited, medianMS: median, audioMS: audioMS, charactersPerMinute: rate)
        }
    }

    private func read<T>(empty: T, _ body: (OpaquePointer, String, String) throws -> T) throws -> T {
        guard FileManager.default.fileExists(atPath: url.path) else { return empty }
        var db: OpaquePointer?
        // A WAL read creates -shm, which READONLY cannot. Never add CREATE.
        let result = sqlite3_open_v2(url.path, &db, SQLITE_OPEN_READWRITE, nil)
        defer { sqlite3_close(db) }
        try check(result)
        guard let db else { return empty }
        try check(sqlite3_busy_timeout(db, 500))
        var columns: Set<String> = []
        try select(db, "PRAGMA table_info(history)") { row in
            if let name = text(row, 1) { columns.insert(name) }
        }
        guard !columns.isEmpty else { return empty }
        // An older database may predate first-visible-text measurement.
        let measured = columns.contains("ax_confirmed") ?
            "CASE WHEN ax_confirmed=1 AND total_ms>=0 THEN total_ms END" : "NULL"
        return try body(db, measured, columns.contains("audio_ms") ? "audio_ms" : "NULL")
    }

    private func select(_ db: OpaquePointer, _ sql: String,
                        bind: (OpaquePointer) throws -> Void = { _ in },
                        row: (OpaquePointer) -> Void) throws {
        var statement: OpaquePointer?
        try check(sqlite3_prepare_v2(db, sql, -1, &statement, nil))
        guard let statement else { return }
        defer { sqlite3_finalize(statement) }
        try bind(statement)
        var code = sqlite3_step(statement)
        while code == SQLITE_ROW {
            row(statement)
            code = sqlite3_step(statement)
        }
        if code != SQLITE_DONE { try check(code) }
    }

    private func check(_ code: Int32) throws {
        if code != SQLITE_OK {
            throw NSError(domain: "FlowType.Library", code: Int(code),
                          userInfo: [NSLocalizedDescriptionKey: L("暂时无法读取本地历史记录（SQLite \(code)）",
                                                                "Couldn’t read local history (SQLite \(code)).")])
        }
    }

    private func text(_ row: OpaquePointer, _ index: Int32) -> String? {
        guard let bytes = sqlite3_column_text(row, index) else { return nil }
        let buffer = UnsafeBufferPointer(start: bytes, count: Int(sqlite3_column_bytes(row, index)))
        return String(decoding: buffer, as: UTF8.self)
    }

    private func milliseconds(_ row: OpaquePointer, _ index: Int32) -> Int? {
        sqlite3_column_type(row, index) == SQLITE_NULL ? nil : Int(sqlite3_column_int64(row, index))
    }
}
