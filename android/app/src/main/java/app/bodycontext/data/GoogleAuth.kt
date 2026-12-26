package app.bodycontext.data

import android.app.Activity
import android.app.PendingIntent
import android.content.Intent
import androidx.credentials.CredentialManager
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import app.bodycontext.BuildConfig
import com.google.android.gms.auth.api.identity.AuthorizationRequest
import com.google.android.gms.auth.api.identity.Identity
import com.google.android.gms.common.api.Scope
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

object GoogleAuth {
    val HEALTH_SCOPES = listOf(
        "https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly",
        "https://www.googleapis.com/auth/googlehealth.sleep.readonly",
        "https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly",
    )

    val configured get() = BuildConfig.WEB_CLIENT_ID.isNotBlank()

    /** Shows Google's account picker and returns an ID token for our backend, or null if the user cancelled. */
    suspend fun signIn(activity: Activity): String? {
        if (!configured) throw ApiException(0, "Google sign-in isn't set up in this build yet (missing web client ID).")
        val option = GetSignInWithGoogleOption.Builder(BuildConfig.WEB_CLIENT_ID).build()
        val request = GetCredentialRequest.Builder().addCredentialOption(option).build()
        return try {
            val credential = CredentialManager.create(activity).getCredential(activity, request).credential
            if (credential is CustomCredential && credential.type == GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL) {
                GoogleIdTokenCredential.createFrom(credential.data).idToken
            } else throw ApiException(0, "Unexpected sign-in result; try again.")
        } catch (e: GetCredentialCancellationException) {
            null
        } catch (e: GetCredentialException) {
            throw ApiException(0, "Google sign-in failed: ${e.message ?: e.type}")
        }
    }

    sealed interface HealthAuth {
        data class Code(val code: String) : HealthAuth
        data class NeedsConsent(val intent: PendingIntent) : HealthAuth
    }

    /** Asks Google for Health access. Either returns a one-time server code right away, or a consent screen to show. */
    suspend fun authorizeHealth(activity: Activity): HealthAuth = suspendCancellableCoroutine { cont ->
        val request = AuthorizationRequest.builder()
            .setRequestedScopes(HEALTH_SCOPES.map { Scope(it) })
            .requestOfflineAccess(BuildConfig.WEB_CLIENT_ID, true)
            .build()
        Identity.getAuthorizationClient(activity).authorize(request)
            .addOnSuccessListener { result ->
                val intent = result.pendingIntent
                val code = result.serverAuthCode
                when {
                    result.hasResolution() && intent != null -> cont.resume(HealthAuth.NeedsConsent(intent))
                    code != null -> cont.resume(HealthAuth.Code(code))
                    else -> cont.resumeWithException(ApiException(0, "Google didn't return an authorization code; try again."))
                }
            }
            .addOnFailureListener { cont.resumeWithException(ApiException(0, "Couldn't open Google consent: ${it.message}")) }
    }

    /** After the consent screen: the one-time code, or null if the user backed out. */
    fun codeFromConsent(activity: Activity, data: Intent?): String? =
        runCatching { Identity.getAuthorizationClient(activity).getAuthorizationResultFromIntent(data).serverAuthCode }.getOrNull()
}
