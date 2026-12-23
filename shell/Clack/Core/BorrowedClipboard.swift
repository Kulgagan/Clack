// BorrowedClipboard.swift (ClackCore): puts a text on the clipboard for one paste and gives back what was there.
//
// The old clipboard used to come back a fixed 250 ms after Cmd+V. An app that was slower than that pasted the old clipboard
// instead of the dictated words. Now the text is handed out when an app asks for it, and the old contents come back a while after that.
// If the user copied something meanwhile, that stays.
//
// Calls: NSPasteboard, NSPasteboardItemDataProvider.
// Needs: the main thread and its run loop.
// Used by: AX/TextInserter.swift (paste), ClackTests/BorrowedClipboardTests.swift.

import AppKit

/// One loan of the clipboard. Keep it until it is over (`isOver`). Calls: see the file header.
public final class BorrowedClipboard: NSObject, NSPasteboardItemDataProvider {
    /// After the first app has read the text: a clipboard manager may have been that one, so the app that pastes gets this long too.
    public static let afterRead: TimeInterval = 1.0
    /// Nobody read it: the paste went nowhere.
    public static let unread: TimeInterval = 6.0

    private let board: NSPasteboard, text: String, afterRead: TimeInterval
    private let before: [[(NSPasteboard.PasteboardType, Data)]]
    private var count = 0
    private var due: DispatchWorkItem?
    public private(set) var wasRead = false
    public private(set) var isOver = false

    /// Take the clipboard: remember what is there and offer `text`, marked as passing so clipboard managers leave it out of their
    /// history. Calls: NSPasteboard. Needs: the main thread.
    public init(_ text: String, on board: NSPasteboard = .general, afterRead: TimeInterval = BorrowedClipboard.afterRead, unread: TimeInterval = BorrowedClipboard.unread) {
        self.board = board
        self.text = text
        self.afterRead = afterRead
        before = (board.pasteboardItems ?? []).map { item in item.types.compactMap { t in item.data(forType: t).map { (t, $0) } } }
        super.init()
        let item = NSPasteboardItem()
        item.setDataProvider(self, forTypes: [.string])
        for mark in ["org.nspasteboard.TransientType", "org.nspasteboard.ConcealedType"] { item.setData(Data(), forType: .init(mark)) }
        board.clearContents()
        board.writeObjects([item])
        count = board.changeCount
        giveBack(in: unread)
    }

    /// An app asks for the text now. Calls: giveBack.
    public func pasteboard(_ pasteboard: NSPasteboard?, item: NSPasteboardItem, provideDataForType type: NSPasteboard.PasteboardType) {
        item.setString(text, forType: type)
        if !wasRead {
            wasRead = true
            DispatchQueue.main.async { self.giveBack(in: self.afterRead) }
        }
    }

    private func giveBack(in seconds: TimeInterval) {
        due?.cancel()
        let w = DispatchWorkItem { [weak self] in self?.end() }
        due = w
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: w)
    }

    /// Put the old contents back, unless the clipboard has been somebody else's since. Calls: NSPasteboard.
    public func end() {
        guard !isOver else { return }
        isOver = true
        due?.cancel()
        guard board.changeCount == count else { return }
        board.clearContents()
        let items = before.filter { !$0.isEmpty }.map { pairs in
            let it = NSPasteboardItem()
            for (t, d) in pairs { it.setData(d, forType: t) }
            return it
        }
        if !items.isEmpty { board.writeObjects(items) }
    }
}
