import CoreGraphics
import Foundation
import Testing
@testable import ClackCore

struct BubblePlaceTests {
    static let main = CGRect(x: 0, y: 0, width: 1470, height: 956), left = CGRect(x: -1920, y: -200, width: 1920, height: 1080)

    @Test(arguments: [CGPoint(x: 700, y: 500), CGPoint(x: 1465, y: 500), CGPoint(x: 2, y: 3), CGPoint(x: 1465, y: 950), CGPoint(x: 700, y: 40)])
    func itIsAlwaysWholeOnTheDisplay(p: CGPoint) {
        let size = CGSize(width: 380, height: 120)
        let o = BubblePlace.origin(point: p, size: size, display: Self.main)
        #expect(Self.main.contains(CGRect(origin: o, size: size)))
    }

    @Test func aDisplayBesideAndAboveIsMeasuredByItsOwnEdges() {
        let size = CGSize(width: 380, height: 60)
        let o = BubblePlace.origin(point: CGPoint(x: -5, y: -190), size: size, display: Self.left)
        #expect(Self.left.contains(CGRect(origin: o, size: size)))
    }

    @Test func inTheMiddleItStaysAboveThePoint() {
        #expect(BubblePlace.origin(point: CGPoint(x: 700, y: 500), size: CGSize(width: 300, height: 40), display: Self.main) == CGPoint(x: 700, y: 450))
    }

    @Test func aLongMessageStaysLonger() {
        #expect(BubblePlace.seconds(toRead: "Copied.") == 4)
        #expect(BubblePlace.seconds(toRead: Array(repeating: "word", count: 25).joined(separator: " ")) == 9)
    }
}
