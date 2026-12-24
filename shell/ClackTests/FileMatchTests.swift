import Foundation
import Testing
@testable import ClackCore

@Suite struct FileMatchTests {
    @Test func saidAndWrittenNamesMeet() {
        #expect(FileMatch.score("Invoice.pdf", said: "invoice.pdf") == 4 && FileMatch.score("Invoice.pdf", said: "invoice") == 3)
        #expect(FileMatch.score("Tax_Return-2026.pdf", said: "tax return 2026") == 3 && FileMatch.score("Tax_Return-2026.pdf", said: "tax return") == 2)
        #expect(FileMatch.score("My final report v2.docx", said: "report") == 1 && FileMatch.score("My final report v2.docx", said: "rapport") == 0 && FileMatch.score("a.pdf", said: "") == 0)
    }

    @Test func oneBestMatchOrAQuestion() {
        let names = ["report old.pdf", "report.pdf", "Quarterly report.pdf"]
        #expect(FileMatch.best(names, said: "report") == [1])
        #expect(FileMatch.best(["report 1.pdf", "report 2.pdf", "x.pdf"], said: "report") == [0, 1])
        #expect(FileMatch.best(names, said: "budget").isEmpty)
    }

    @Test func aNewNameKeepsTheEnding() {
        for (old, new, folder, want) in [("Invoice.pdf", "March invoice", false, "March invoice.pdf"), ("Invoice.pdf", "March invoice.pdf", false, "March invoice.pdf"), ("a.txt", "a.md", false, "a.md"),
                                         ("Stuff", "Archive 2026", true, "Archive 2026"), ("a.pdf", "Letter to Dr. Lee", false, "Letter to Dr. Lee.pdf"), ("a.pdf", "plan 1.2", false, "plan 1.2.pdf"), ("a.pdf", "in/out: 3", false, "in-out- 3.pdf")] {
            #expect(FileMatch.renamed(old, to: new, isFolder: folder) == want, "\(new)")
        }
    }

    @Test func copiesGetAFreeName() {
        let there: Set = ["a.pdf", "a copy.pdf", "a copy 2.pdf"]
        #expect(FileMatch.copyName(of: "a.pdf") { there.contains($0) } == "a copy 3.pdf")
        #expect(FileMatch.copyName(of: "Folder") { _ in false } == "Folder copy")
    }
}
