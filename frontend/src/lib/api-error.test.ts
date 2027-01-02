import { describe, expect, it } from "vitest"

import { getApiErrorMessage } from "@/lib/api-error"
import { authErrorMessage } from "@/lib/auth-errors"

const URL_SENTENCE = "Enter a valid website address, for example https://example.com."

function answer(body: unknown, status = 422) {
  return Response.json(body, { status })
}

describe("getApiErrorMessage", () => {
  it("shows a text detail as it is", async () => {
    await expect(getApiErrorMessage(answer({ detail: "Scan limit reached." }, 429))).resolves.toBe("Scan limit reached.")
  })

  it("turns a list of input errors into sentences without repeats", async () => {
    const detail = [
      { type: "url_parsing", loc: ["body", "url"], msg: "Input should be a valid URL, relative URL without a base" },
      { loc: ["body", "url"], msg: "URL scheme should be 'http' or 'https'" },
      { loc: ["body", "password"], msg: "Value error, Use at least 8 characters" },
      { loc: ["body", "name"], msg: "Field required." },
      { loc: ["body", "page_limit"] },
      null,
    ]

    await expect(getApiErrorMessage(answer({ detail }))).resolves.toBe(
      `${URL_SENTENCE} Use at least 8 characters. Field required.`
    )
  })

  it.each([[{ detail: [] }], [{ detail: [{ loc: ["body", "name"] }] }], [{ detail: "" }], [{ detail: { a: 1 } }], [null]])(
    "uses the fallback when %j has nothing readable",
    async (body) => {
      await expect(getApiErrorMessage(answer(body), "Scan request failed.")).resolves.toBe("Scan request failed.")
    }
  )

  it.each([502, 503, 504])("says the server is not available for an HTML %i page", async (status) => {
    const response = new Response("<html>Bad gateway</html>", { status })

    await expect(getApiErrorMessage(response)).resolves.toBe(authErrorMessage("unavailable", ""))
  })

  it("keeps the text of the API for a 503 that explains itself", async () => {
    await expect(getApiErrorMessage(answer({ detail: "We cannot send emails right now." }, 503))).resolves.toBe(
      "We cannot send emails right now."
    )
  })

  it("uses the default fallback for other answers that are not JSON", async () => {
    await expect(getApiErrorMessage(new Response("<html></html>", { status: 500 }))).resolves.toBe("Request failed.")
  })
})
