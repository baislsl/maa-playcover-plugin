import Foundation
import Metal

@main
struct RequestTests {
    static func main() async {
        let state = MetalCaptureState()
        let start = DispatchTime.now()
        do {
            _ = try await withCheckedThrowingContinuation { continuation in
                state.register(MetalCaptureRequest(continuation))
            }
            fatalError("Unexpected frame without a presenter")
        } catch MetalCaptureError.timedOut {
            let ms = (DispatchTime.now().uptimeNanoseconds - start.uptimeNanoseconds) / 1_000_000
            precondition(ms >= 140 && ms < 1000)
            print("No presenter timed out in \(ms) ms")
        } catch { fatalError("Unexpected error: \(error)") }

        guard let queue = MTLCreateSystemDefaultDevice()?.makeCommandQueue() else {
            fatalError("Run on a Mac with a Metal device")
        }
        state.initialize(commandQueue: queue)
        precondition(state.take() == nil)
        do {
            _ = try await withCheckedThrowingContinuation { continuation in
                let request = MetalCaptureRequest(continuation)
                state.register(request)
                precondition(state.take()?.1 === request)
                DispatchQueue.global().asyncAfter(deadline: .now() + .milliseconds(250)) {
                    request.finish(.failure(MetalCaptureError.unavailable))
                }
            }
            fatalError("Unexpected frame from stalled GPU")
        } catch MetalCaptureError.timedOut {
            print("Stalled blit timed out")
        } catch { fatalError("Unexpected error: \(error)") }

        for _ in 0..<100 {
            do {
                _ = try await withCheckedThrowingContinuation { continuation in
                    let request = MetalCaptureRequest(continuation)
                    state.register(request)
                    precondition(state.take()?.1 === request)
                    DispatchQueue.concurrentPerform(iterations: 8) { _ in
                        request.finish(.failure(MetalCaptureError.unavailable))
                    }
                }
                fatalError("Unexpected frame")
            } catch MetalCaptureError.unavailable {
                continue
            } catch { fatalError("Unexpected error: \(error)") }
        }
        try? await Task.sleep(nanoseconds: 300_000_000)
        precondition(state.take() == nil)
        print("Late and duplicate completions ignored")
    }
}
