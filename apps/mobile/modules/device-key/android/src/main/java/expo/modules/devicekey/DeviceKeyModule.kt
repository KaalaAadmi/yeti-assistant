package expo.modules.devicekey

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import android.util.Base64
import androidx.biometric.BiometricPrompt
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import expo.modules.kotlin.Promise
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec

// The Android half of the approval key. Same interface as the iOS module.
// ponytail: written, never run. Android is tested in session 2 (docs/27-m12-plan.md).
// Keystore key, StrongBox when the phone has it and otherwise the TEE, user authentication required.

private const val STORE = "AndroidKeyStore"

private fun alias(label: String) = "yeti.approval.$label"
private fun b64url(bytes: ByteArray) =
  Base64.encodeToString(bytes, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)

class KeyGone : CodedException("KeyGone", "This phone's approval key is gone or no longer valid. Register it again.", null)
class Cancelled : CodedException("Cancelled", "Biometric check was cancelled.", null)
class KeyFailed(why: String) : CodedException("KeyFailed", "The approval key failed: $why", null)

class DeviceKeyModule : Module() {
  private fun store() = KeyStore.getInstance(STORE).apply { load(null) }

  override fun definition() = ModuleDefinition {
    Name("DeviceKey")

    Function("isSecureHardwareAvailable") { true } // Keystore always backs onto a TEE on certified phones.

    AsyncFunction("createKey") { label: String ->
      val ks = store()
      if (ks.containsAlias(alias(label))) ks.deleteEntry(alias(label))
      fun spec(strongBox: Boolean) =
        KeyGenParameterSpec.Builder(alias(label), KeyProperties.PURPOSE_SIGN)
          .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
          .setDigests(KeyProperties.DIGEST_SHA256)
          .setUserAuthenticationRequired(true)
          .setInvalidatedByBiometricEnrollment(true)
          .setIsStrongBoxBacked(strongBox)
          .build()
      val generator = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, STORE)
      try {
        generator.initialize(spec(true))
        b64url(generator.generateKeyPair().public.encoded) // SubjectPublicKeyInfo, which core accepts.
      } catch (e: StrongBoxUnavailableException) {
        generator.initialize(spec(false))
        b64url(generator.generateKeyPair().public.encoded)
      } catch (e: Exception) {
        throw KeyFailed(e.message ?: "create")
      }
    }

    AsyncFunction("sign") { label: String, message: String, promise: Promise ->
      val key = try {
        store().getKey(alias(label), null) as? PrivateKey
      } catch (e: Exception) {
        null
      } ?: throw KeyGone()
      val signature = Signature.getInstance("SHA256withECDSA")
      try {
        signature.initSign(key)
      } catch (e: android.security.keystore.KeyPermanentlyInvalidatedException) {
        throw KeyGone()
      }
      val activity = appContext.currentActivity as? FragmentActivity ?: throw KeyFailed("no activity")
      activity.runOnUiThread {
        val prompt = BiometricPrompt(
          activity,
          ContextCompat.getMainExecutor(activity),
          object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
              try {
                val signed = result.cryptoObject!!.signature!!
                signed.update(message.toByteArray(Charsets.UTF_8))
                promise.resolve(b64url(signed.sign())) // DER, as core expects.
              } catch (e: Exception) {
                promise.reject(KeyFailed(e.message ?: "sign"))
              }
            }

            override fun onAuthenticationError(code: Int, text: CharSequence) {
              promise.reject(if (code == BiometricPrompt.ERROR_USER_CANCELED || code == BiometricPrompt.ERROR_NEGATIVE_BUTTON) Cancelled() else KeyFailed(text.toString()))
            }
          },
        )
        prompt.authenticate(
          BiometricPrompt.PromptInfo.Builder()
            .setTitle("Approve with your fingerprint or face")
            .setNegativeButtonText("Cancel")
            .setAllowedAuthenticators(androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_STRONG)
            .build(),
          BiometricPrompt.CryptoObject(signature),
        )
      }
    }

    AsyncFunction("deleteKey") { label: String ->
      val ks = store()
      if (ks.containsAlias(alias(label))) ks.deleteEntry(alias(label))
    }
  }
}
