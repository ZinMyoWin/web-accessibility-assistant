import { getServerSession } from "next-auth"
import { z } from "zod"
import { authOptions } from "@/lib/auth-options"
import { authenticate, createDelegation } from "./auth"
import { McpBackendClient } from "./backend"
import { getMcpConfig, McpHttpError, type McpConfig } from "./config"
import { mcpErrorResponse, validateMcpOrigin } from "./http"

export async function getMcpLinkStatus(config: McpConfig, appToken: string, signal: AbortSignal) {
  const backend = new McpBackendClient(config, "", signal)
  return backend.request("/link", z.object({ linked: z.boolean() }), {
    headers: { Authorization: `Bearer ${appToken}` },
  })
}

export async function linkMcpIdentity(request: Request, config: McpConfig, appToken: string) {
  const identity = await authenticate(request, config)
  const assertion = await createDelegation(identity, config)
  const backend = new McpBackendClient(config, assertion, request.signal)
  return backend.request("/link", z.object({ linked: z.literal(true), user_id: z.string().uuid() }), {
    method: "POST",
    headers: { Authorization: `Bearer ${appToken}`, "X-MCP-Assertion": assertion },
  })
}

export async function handleLinkRequest(request: Request): Promise<Response> {
  try {
    const config = getMcpConfig()
    validateMcpOrigin(request, config, request.method !== "GET")
    const session = await getServerSession(authOptions)
    if (!session?.accessToken) throw new McpHttpError(401, "Sign in to AccessAudit before managing MCP access.", "app_session_required")
    if (request.method === "GET") {
      const output = await getMcpLinkStatus(config, session.accessToken, request.signal)
      return Response.json(output, { headers: { "Cache-Control": "no-store" } })
    }
    if (request.method === "DELETE") {
      const backend = new McpBackendClient(config, "", request.signal)
      const output = await backend.request("/link", z.object({ unlinked: z.number().int().nonnegative() }), {
        method: "DELETE",
        headers: { Authorization: `Bearer ${session.accessToken}` },
      })
      return Response.json(output, { headers: { "Cache-Control": "no-store" } })
    }
    if (request.method !== "POST") throw new McpHttpError(405, "Use GET for link status, POST to link, or DELETE to revoke MCP access.")
    const output = await linkMcpIdentity(request, config, session.accessToken)
    return Response.json(output, { headers: { "Cache-Control": "no-store" } })
  } catch (error) {
    return mcpErrorResponse(error)
  }
}
