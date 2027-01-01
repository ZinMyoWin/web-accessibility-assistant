"use client"

import {
  createContext,
  useContext,
  useEffect,
  useRef,
  type ReactNode,
} from "react"
import {
  SessionProvider,
  signIn as authSignIn,
  signOut as authSignOut,
  useSession,
} from "next-auth/react"
import { onSessionEnded } from "@/lib/api"
import { logout, type AuthUser } from "@/lib/auth"
import { authErrorMessage } from "@/lib/auth-errors"

type AuthStatus = "loading" | "authenticated" | "anonymous"

type AuthContextValue = {
  status: AuthStatus
  user: AuthUser | null
  token: string | null
  signIn: (
    email: string,
    password: string,
    remember?: boolean
  ) => Promise<void>
  confirmEmail: (token: string, password: string) => Promise<void>
  signInWithGoogle: (callbackUrl?: string) => Promise<void>
  signOut: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  return (
    <SessionProvider>
      <AuthContextProvider>{children}</AuthContextProvider>
    </SessionProvider>
  )
}

function AuthContextProvider({ children }: { children: ReactNode }) {
  const { data: session, status: sessionStatus } = useSession()
  const status: AuthStatus =
    sessionStatus === "loading"
      ? "loading"
      : session?.accessToken
        ? "authenticated"
        : "anonymous"
  const token = session?.accessToken ?? null
  const user = session?.user
    ? {
        id: session.user.id,
        name: session.user.name,
        email: session.user.email,
        created_at: session.user.created_at,
      }
    : null

  const tokenRef = useRef(token)
  tokenRef.current = token
  const isSigningOut = useRef(false)

  useEffect(
    () =>
      onSessionEnded((endedToken) => {
        // A late answer to an earlier login must not end the present one.
        if (endedToken !== tokenRef.current || isSigningOut.current) return
        isSigningOut.current = true
        const page = encodeURIComponent(window.location.pathname + window.location.search)
        authSignOut({ callbackUrl: `/login?error=session_ended&callbackUrl=${page}` }).catch(() => {
          // The website could not be reached. The next refused request tries again.
          isSigningOut.current = false
        })
      }),
    []
  )

  async function signIn(email: string, password: string, remember = false) {
    const response = await authSignIn("credentials", {
      email,
      password,
      remember: remember ? "true" : "false",
      redirect: false,
    })

    if (!response?.ok) {
      throw new Error(authErrorMessage(response?.error, "Invalid email or password."))
    }
  }

  /** Confirm the address with the emailed link, and log in at the same time. */
  async function confirmEmail(token: string, password: string) {
    const response = await authSignIn("credentials", {
      verificationToken: token,
      password,
      remember: "true",
      redirect: false,
    })

    if (!response?.ok) {
      throw new Error(authErrorMessage(response?.error, 'The password is not correct. If you do not know it, use "Forgot password?".'))
    }
  }

  async function signInWithGoogle(callbackUrl = "/dashboard") {
    // Redirects to Google; on success the NextAuth callbacks exchange the
    // verified profile for a backend session token.
    await authSignIn("google", { callbackUrl })
  }

  async function signOut() {
    // A running scan keeps asking the API. Its refused request must not show
    // "Your login has ended" to a user who logs out.
    isSigningOut.current = true
    try {
      if (token) {
        // The backend ends the session on its side. If it is down, the user must
        // still be logged out on this computer.
        await logout(token).catch(() => undefined)
      }
      await authSignOut({ redirect: false })
    } finally {
      isSigningOut.current = false
    }
  }

  return (
    <AuthContext.Provider
      value={{
        status,
        user,
        token,
        signIn,
        confirmEmail,
        signInWithGoogle,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider")
  }
  return context
}
