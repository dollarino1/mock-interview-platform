import { type FormEvent, useEffect, useState } from "react";
import { devLogin, getAuthConfig, oauthLoginUrl } from "./api";
import type { AuthConfig } from "./generated/contracts";
import { Brand, Eyebrow, KaiFox, pill } from "./ui";

const PROVIDER_LABELS: Record<AuthConfig["providers"][number], string> = {
  github: "Continue with GitHub",
  google: "Continue with Google",
};

/** Why the last sign-in failed, from the OAuth callback's ?auth_error= (shown once). */
const SIGN_IN_FAILED = "Sign-in didn't complete. Please try again.";
const AUTH_ERRORS: Partial<Record<string, string>> = {
  failed: SIGN_IN_FAILED,
  no_verified_email: "Your account has no verified email address, so we can't sign you in with it.",
};

function takeAuthError(): string | null {
  const url = new URL(window.location.href);
  const code = url.searchParams.get("auth_error");
  if (!code) return null;
  url.searchParams.delete("auth_error");
  window.history.replaceState(null, "", url);
  return AUTH_ERRORS[code] ?? SIGN_IN_FAILED;
}

export function SignIn({ onSignedIn, onCancel }: { onSignedIn: () => void; onCancel: () => void }) {
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [error, setError] = useState<string | null>(takeAuthError);
  const [email, setEmail] = useState("");

  useEffect(() => {
    const ctrl = new AbortController();
    getAuthConfig(ctrl.signal)
      .then(setConfig)
      .catch((e: unknown) => {
        if (!ctrl.signal.aborted) setError(`Couldn't reach the server: ${String(e)}`);
      });
    return () => ctrl.abort();
  }, []);

  async function onDevLogin(e: FormEvent) {
    e.preventDefault();
    try {
      await devLogin(email.trim());
      onSignedIn();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  const nothingEnabled = config !== null && config.providers.length === 0 && !config.dev_login;

  return (
    <div className="flex min-h-full flex-col items-center justify-center gap-6 px-4 py-10">
      <Brand />
      <main className="w-full max-w-sm rounded-panel border border-line bg-panel p-8">
        <div className="flex h-[68px] w-[68px] items-center justify-center rounded-card border border-line bg-page">
          <KaiFox speaking={false} />
        </div>
        <h1 className="mt-5 text-2xl font-bold">Sign in to keep practising</h1>
        <p className="mt-2 text-sm leading-5 text-ink-muted">
          Your interviews and debriefs are saved to your account. A guest interview you already did
          comes with you.
        </p>

        <div className="mt-6 flex flex-col gap-3">
          {config?.providers.map((p) => (
            <a key={p} href={oauthLoginUrl(p)} className={`${pill.primary} h-11`}>
              {PROVIDER_LABELS[p]}
            </a>
          ))}
        </div>

        {config?.dev_login && (
          <form onSubmit={onDevLogin} className="mt-6 border-t border-hairline pt-6">
            <label htmlFor="dev-email">
              <Eyebrow>Development sign-in</Eyebrow>
            </label>
            <div className="mt-2 flex gap-2">
              <input
                id="dev-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="h-[38px] min-w-0 flex-1 rounded-pill border border-line-input bg-field px-3.5 text-sm text-white outline-none placeholder:text-ink-subtle focus:border-ink-accent"
              />
              <button type="submit" className={pill.outline}>
                Sign in
              </button>
            </div>
          </form>
        )}

        {nothingEnabled && (
          <p className="mt-6 text-sm text-geo-orange">
            No sign-in method is configured. Set GITHUB_CLIENT_ID / GOOGLE_CLIENT_ID (or DEV_LOGIN for
            local development) on the server.
          </p>
        )}
        {error && (
          <p className="mt-4 text-sm text-geo-red" role="alert">
            {error}
          </p>
        )}
      </main>
      <button type="button" onClick={onCancel} className="text-sm text-ink-muted hover:text-white">
        ← Back
      </button>
    </div>
  );
}
