import Foundation
import UserNotifications
import AgentBridgeKit

final class NotificationService: NSObject, UNUserNotificationCenterDelegate {
    private var permissionGranted = false
    private var prepared = false

    func prepare() {
        guard !prepared else { return }
        prepared = true
        let center = UNUserNotificationCenter.current()
        center.delegate = self
        center.requestAuthorization(options: [.alert, .sound, .badge]) { [weak self] granted, _ in
            self?.permissionGranted = granted
        }
    }

    func post(transition: StatusTransition) {
        let content = UNMutableNotificationContent()
        if transition.to == TaskStatus.waitingInput.rawValue {
            content.title = "Task waiting for input"
            content.body = "\(transition.taskId): \(transition.purpose)"
        } else if transition.to == TaskStatus.done.rawValue {
            content.title = "Task completed"
            content.body = "\(transition.taskId): \(transition.purpose)"
        } else {
            content.title = "Task failed"
            content.body = "\(transition.taskId): \(transition.purpose)"
        }
        content.sound = .default
        let request = UNNotificationRequest(
            identifier: "\(transition.taskId)-\(transition.to)-\(UUID().uuidString)",
            content: content,
            trigger: nil
        )
        UNUserNotificationCenter.current().add(request) { _ in
            // Unbundled `swift run` sessions and denied permission fail quietly.
        }
    }

    func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification
    ) async -> UNNotificationPresentationOptions {
        [.banner, .sound]
    }
}
