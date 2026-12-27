import ExpoModulesCore
import CryptoKit
import LocalAuthentication
import Security

// The approval key. A P-256 key made inside the Secure Enclave, so the private half can never be
// read, copied or backed up. Every signature asks for Face ID, and the key stops working when the
// enrolled faces change (.biometryCurrentSet). The phone then registers a new key.
// Not tested on a real iPhone at work. See docs/HOME-TESTS.md section 8.

final class NeedsRealDevice: Exception, @unchecked Sendable {
  override var reason: String { "Approvals need a real iPhone. The Simulator has no Secure Enclave." }
  override var code: String { "NeedsRealDevice" }
}

final class KeyGone: Exception, @unchecked Sendable {
  override var reason: String { "This iPhone's approval key is gone or no longer valid. Register it again." }
  override var code: String { "KeyGone" }
}

final class Cancelled: Exception, @unchecked Sendable {
  override var reason: String { "Face ID was cancelled." }
  override var code: String { "Cancelled" }
}

final class KeyFailed: GenericException<String>, @unchecked Sendable {
  override var reason: String { "The approval key failed: \(param)" }
  override var code: String { "KeyFailed" }
}

private func tag(_ label: String) -> Data { Data("yeti.approval.\(label)".utf8) }

private func b64url(_ data: Data) -> String {
  data.base64EncodedString()
    .replacingOccurrences(of: "+", with: "-")
    .replacingOccurrences(of: "/", with: "_")
    .replacingOccurrences(of: "=", with: "")
}

private func lookup(_ label: String, context: LAContext? = nil) -> [String: Any] {
  var query: [String: Any] = [
    kSecClass as String: kSecClassKey,
    kSecAttrApplicationTag as String: tag(label),
    kSecAttrKeyType as String: kSecAttrKeyTypeECSECPrimeRandom,
    kSecReturnRef as String: true,
  ]
  if let context { query[kSecUseAuthenticationContext as String] = context }
  return query
}

// Deleting must be known to have worked: a key left behind would belong to whoever had the phone.
// No kSecReturnRef here, which a delete doesn't take.
private func wipe(_ label: String) throws {
  let query: [String: Any] = [kSecClass as String: kSecClassKey, kSecAttrApplicationTag as String: tag(label)]
  let status = SecItemDelete(query as CFDictionary)
  guard status == errSecSuccess || status == errSecItemNotFound else { throw KeyFailed("delete \(status)") }
}

public class DeviceKeyModule: Module {
  public func definition() -> ModuleDefinition {
    Name("DeviceKey")

    Function("isSecureHardwareAvailable") { () -> Bool in
      #if targetEnvironment(simulator)
        return false
      #else
        return SecureEnclave.isAvailable
      #endif
    }

    // Makes the key (replacing one with the same label) and returns the public point, base64url.
    AsyncFunction("createKey") { (label: String) -> String in
      #if targetEnvironment(simulator)
        throw NeedsRealDevice()
      #else
        guard SecureEnclave.isAvailable else { throw NeedsRealDevice() }
        try wipe(label)
        var error: Unmanaged<CFError>?
        guard let access = SecAccessControlCreateWithFlags(
          nil,
          kSecAttrAccessibleWhenPasscodeSetThisDeviceOnly,
          [.privateKeyUsage, .biometryCurrentSet],
          &error
        ) else { throw KeyFailed(error?.takeRetainedValue().localizedDescription ?? "access control") }
        let attributes: [String: Any] = [
          kSecAttrKeyType as String: kSecAttrKeyTypeECSECPrimeRandom,
          kSecAttrKeySizeInBits as String: 256,
          kSecAttrTokenID as String: kSecAttrTokenIDSecureEnclave,
          kSecPrivateKeyAttrs as String: [
            kSecAttrIsPermanent as String: true,
            kSecAttrApplicationTag as String: tag(label),
            kSecAttrAccessControl as String: access,
          ],
        ]
        guard let priv = SecKeyCreateRandomKey(attributes as CFDictionary, &error),
          let pub = SecKeyCopyPublicKey(priv),
          let point = SecKeyCopyExternalRepresentation(pub, &error) as Data?
        else { throw KeyFailed(error?.takeRetainedValue().localizedDescription ?? "create") }
        return b64url(point)
      #endif
    }

    // Signs the message (UTF-8) with ECDSA P-256 SHA-256 after Face ID. Returns DER, base64url.
    AsyncFunction("sign") { (label: String, message: String) -> String in
      #if targetEnvironment(simulator)
        throw NeedsRealDevice()
      #else
        let context = LAContext()
        context.localizedReason = "Approve with Face ID"
        var ref: CFTypeRef?
        let found = SecItemCopyMatching(lookup(label, context: context) as CFDictionary, &ref)
        guard found == errSecSuccess, let ref else { throw KeyGone() }
        let key = ref as! SecKey
        var error: Unmanaged<CFError>?
        guard let signature = SecKeyCreateSignature(
          key, .ecdsaSignatureMessageX962SHA256, Data(message.utf8) as CFData, &error
        ) as Data? else {
          let failure = error?.takeRetainedValue()
          let code = failure.map { CFErrorGetCode($0) } ?? 0
          // -128 is errSecUserCanceled. -25293 and -25300 are an invalidated or missing key.
          if code == -128 { throw Cancelled() }
          if code == -25293 || code == -25300 || code == -25308 { throw KeyGone() }
          throw KeyFailed(failure?.localizedDescription ?? "sign")
        }
        return b64url(signature)
      #endif
    }

    AsyncFunction("deleteKey") { (label: String) -> Void in
      try wipe(label)
    }
  }
}
