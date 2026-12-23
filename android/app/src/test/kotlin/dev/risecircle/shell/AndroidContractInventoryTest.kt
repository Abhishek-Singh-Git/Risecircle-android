package dev.risecircle.shell

import dev.risecircle.shell.core.network.AuthApi
import dev.risecircle.shell.core.network.CirclesApi
import dev.risecircle.shell.core.network.ProtectedAuthApi
import dev.risecircle.shell.core.network.SafetyApi
import dev.risecircle.shell.core.push.InboxWrites
import dev.risecircle.shell.core.push.PushApi
import dev.risecircle.shell.core.realtime.SyncApi
import dev.risecircle.shell.feature.challenges.ChallengesApi
import dev.risecircle.shell.feature.challenges.CompetitionApi
import dev.risecircle.shell.feature.chat.ChatApi
import dev.risecircle.shell.feature.consent.ConsentApi
import dev.risecircle.shell.feature.disputes.DisputesApi
import dev.risecircle.shell.feature.goals.GoalsApi
import dev.risecircle.shell.feature.goals.HistoryApi
import dev.risecircle.shell.feature.partners.PartnersApi
import dev.risecircle.shell.feature.profile.deletion.DeletionApi
import dev.risecircle.shell.feature.proof.ProofApi
import dev.risecircle.shell.feature.rankings.RankingsApi
import dev.risecircle.shell.feature.rituals.RitualsApi
import dev.risecircle.shell.feature.support.SupportApi
import dev.risecircle.shell.feature.today.TodayApi
import dev.risecircle.shell.feature.wellbeing.intervention.InterventionsApi
import java.io.File
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

/** Compare the actual compiled Retrofit annotations with the checked-in server contract. */
class AndroidContractInventoryTest {
    private val services = listOf(
        AuthApi::class.java,
        CirclesApi::class.java,
        ProtectedAuthApi::class.java,
        SafetyApi::class.java,
        InboxWrites::class.java,
        PushApi::class.java,
        SyncApi::class.java,
        ChallengesApi::class.java,
        CompetitionApi::class.java,
        ChatApi::class.java,
        ConsentApi::class.java,
        DisputesApi::class.java,
        GoalsApi::class.java,
        HistoryApi::class.java,
        PartnersApi::class.java,
        DeletionApi::class.java,
        ProofApi::class.java,
        RankingsApi::class.java,
        RitualsApi::class.java,
        SupportApi::class.java,
        TodayApi::class.java,
        InterventionsApi::class.java,
    )
    private val variable = Regex("[{]([^}]+)[}]")
    private val publicPosts = setOf(
        "/v1/auth/register", "/v1/auth/otp/send", "/v1/auth/verify", "/v1/auth/login",
        "/v1/auth/refresh", "/v1/auth/password/request", "/v1/auth/password/verify",
        "/v1/auth/password/confirm"
    )

    @Test fun retrofitRoutesHeadersInputsAndHistoryMatchOpenApi() {
        val spec = File(checkNotNull(System.getProperty("rise.contracts")), "openapi.json")
        val paths = Json.parseToJsonElement(spec.readText()).jsonObject.getValue("paths").jsonObject
        val calls = mutableSetOf<String>()
        for (api in services) {
            for (method in api.declaredMethods.filterNot { it.isSynthetic }) {
                val (verb, url) = method.annotations.mapNotNull { annotation ->
                    when (annotation) {
                        is GET -> "get" to annotation.value
                        is PUT -> "put" to annotation.value
                        is PATCH -> "patch" to annotation.value
                        is POST -> "post" to annotation.value
                        is DELETE -> "delete" to annotation.value
                        else -> null
                    }
                }.single()
                val path = url.substringBefore('?')
                val call = "$verb $url"
                assertTrue("Duplicate Retrofit call $call", calls.add(call))
                val route = paths.keys.single { variable.replace(it, "{}") == variable.replace(path, "{}") }
                val operation = paths.getValue(route).jsonObject.getValue(verb).jsonObject
                val args = method.parameterAnnotations.flatMap { it.toList() }
                val headers = args.filterIsInstance<Header>().map { it.value.lowercase() }
                val query = args.filterIsInstance<Query>().map { it.value } +
                    url.substringAfter('?', "").split('&').filter { it.isNotBlank() }.map { it.substringBefore('=') }
                val parameters = operation["parameters"]?.jsonArray.orEmpty().map { it.jsonObject }
                val names = parameters.filter { it.getValue("in").jsonPrimitive.content == "query" }
                    .map { it.getValue("name").jsonPrimitive.content }
                assertTrue(call, names.containsAll(query))
                for (param in parameters) {
                    if (param["required"]?.jsonPrimitive?.content != "true") continue
                    val name = param.getValue("name").jsonPrimitive.content
                    when (param.getValue("in").jsonPrimitive.content) {
                        "query" -> assertTrue("$call requires $name", name in query)
                        "header" -> assertTrue("$call requires $name", name.lowercase() in headers)
                    }
                }
                assertEquals(call, variable.findAll(path).map { it.groupValues[1] }.toSet(),
                    args.filterIsInstance<Path>().map { it.value }.toSet())
                assertEquals(call, "requestBody" in operation, args.any { it is Body })
                val receipt = call == "get /v1/erasure-status"
                val needsBearer = !receipt && !(verb == "post" && path in publicPosts)
                assertEquals(call, if (needsBearer) 1 else 0, headers.count { it == "authorization" })
                assertEquals(call, if (receipt) 1 else 0, headers.count { it == "x-erasure-receipt" })
            }
        }
        assertTrue("History must request archived results", "get /v1/me/challenges?view=history" in calls)
    }
}
