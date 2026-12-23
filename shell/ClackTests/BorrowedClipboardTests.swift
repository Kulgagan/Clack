import AppKit
import Testing
@testable import ClackCore

/// On a clipboard of its own, never the user's.
@Suite(.serialized) @MainActor struct BorrowedClipboardTests {
    let board = NSPasteboard.withUniqueName()

    private func wait(_ s: TimeInterval) async { try? await Task.sleep(nanoseconds: UInt64(s * 1e9)) }

    private func copied(_ s: String) {
        board.clearContents()
        board.setString(s, forType: .string)
    }

    @Test func aSlowAppGetsTheTextAndTheOldClipboardComesBack() async {
        copied("what I copied before")
        let loan = BorrowedClipboard("dictated text", on: board, afterRead: 0.1, unread: 5)
        await wait(0.6)  // longer than the 0.25 s after which the old clipboard used to be pasted
        #expect(board.string(forType: .string) == "dictated text" && loan.wasRead)
        await wait(0.4)
        #expect(loan.isOver && board.string(forType: .string) == "what I copied before")
    }

    @Test func nobodyPastesAndItComesBackAnyway() async {
        copied("before")
        let loan = BorrowedClipboard("text", on: board, afterRead: 0.1, unread: 0.2)
        await wait(0.5)
        #expect(loan.isOver && !loan.wasRead && board.string(forType: .string) == "before")
    }

    @Test func whatTheUserCopiesMeanwhileStays() async {
        copied("before")
        let loan = BorrowedClipboard("text", on: board, afterRead: 0.1, unread: 0.3)
        copied("copied just now")
        await wait(0.6)
        #expect(loan.isOver && board.string(forType: .string) == "copied just now")
    }

    @Test func anEmptyClipboardIsEmptyAgainAndAPictureIsStillOne() async {
        board.clearContents()
        BorrowedClipboard("text", on: board, afterRead: 0.1, unread: 5).end()
        #expect(board.string(forType: .string) == nil)
        board.clearContents()
        board.setData(Data([1, 2, 3]), forType: .png)
        BorrowedClipboard("text", on: board, afterRead: 0.1, unread: 5).end()
        #expect(board.data(forType: .png) == Data([1, 2, 3]))
    }
}
