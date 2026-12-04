"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { usePathname } from "next/navigation";

// Same backend as CapiModel, budget-fr and policyengine-fr: a public,
// INSERT-only key on the shared `feedback` table (RLS enforces this). The
// daily email is sent by the `feedback-digest` Edge Function in Supabase,
// which groups rows by the "lvtshift | …" prefix written below.
// The URL is also hard-coded in the CSP (connect-src, repo-root vercel.json):
// change both together.
const SUPABASE_URL = "https://sqsqkspbwlvplbrypgpe.supabase.co";
const SUPABASE_ANON_KEY = "sb_publishable_5YWOmdPqypr5KtxeNZffgQ_chgjlFVT";

const APP_NAME = "lvtshift";

type Status = "idle" | "loading" | "success" | "error";

export default function FeedbackWidget() {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [honeypot, setHoneypot] = useState("");
  const [status, setStatus] = useState<Status>("idle");

  const triggerRef = useRef<HTMLButtonElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  // Timer handles are stored here so they can be cancelled on reopen/unmount.
  // `undefined` (not null) because clearTimeout() in TypeScript does not accept null.
  const closeTimerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const focusTimerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const successRef = useRef<HTMLDivElement>(null);
  // Set when a press starts on the backdrop itself, so selecting text in the
  // dialog and releasing outside it does not close (and wipe) the form.
  const pressedBackdrop = useRef(false);

  const close = useCallback(() => {
    setOpen(false);
    clearTimeout(closeTimerRef.current);
    closeTimerRef.current = setTimeout(() => {
      setMessage("");
      setName("");
      setEmail("");
      setHoneypot("");
      setStatus("idle");
      triggerRef.current?.focus();
    }, 150);
  }, []);

  useEffect(
    () => () => {
      clearTimeout(closeTimerRef.current);
      clearTimeout(focusTimerRef.current);
    },
    [],
  );

  useEffect(() => {
    if (!open) return undefined;
    clearTimeout(closeTimerRef.current);
    focusTimerRef.current = setTimeout(() => textareaRef.current?.focus(), 0);
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      clearTimeout(focusTimerRef.current);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open, close]);

  useEffect(() => {
    if (status === "success") successRef.current?.focus();
  }, [status]);

  const submit = useCallback(
    async (e: FormEvent) => {
      e.preventDefault();
      if (!message.trim()) return;
      // Bots fill every field; pretend success and store nothing.
      if (honeypot.trim()) {
        setStatus("success");
        return;
      }
      setStatus("loading");
      const page = `${APP_NAME} | ${pathname || "/"}`.slice(0, 240);
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 10_000);
      try {
        const res = await fetch(`${SUPABASE_URL}/rest/v1/feedback`, {
          method: "POST",
          signal: controller.signal,
          headers: {
            "Content-Type": "application/json",
            apikey: SUPABASE_ANON_KEY,
            Authorization: `Bearer ${SUPABASE_ANON_KEY}`,
            Prefer: "return=minimal",
          },
          body: JSON.stringify({
            message: message.trim(),
            name: name.trim() || null,
            email: email.trim() || null,
            page,
          }),
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        setStatus("success");
      } catch {
        setStatus("error");
      } finally {
        clearTimeout(timeoutId);
      }
    },
    [message, name, email, honeypot, pathname],
  );

  const field =
    "mt-1 block w-full rounded border border-lisere bg-white px-3 py-2 text-sm text-encre " +
    "focus:border-marine focus:outline-none disabled:opacity-60";

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setOpen(true)}
        aria-label="Laisser un commentaire ou signaler une erreur"
        title="Votre avis"
        className="fixed bottom-4 right-4 z-40 flex items-center gap-2 rounded-full bg-marine px-4 py-2 text-sm text-creme shadow-lg hover:bg-rouge print:hidden"
      >
        <span aria-hidden="true">✉</span>
        <span>Votre avis</span>
      </button>

      {open && (
        <div
          className="fixed inset-0 z-50 flex items-end justify-center bg-encre/40 p-4 sm:items-center print:hidden"
          onMouseDown={(e) => {
            pressedBackdrop.current = e.target === e.currentTarget;
          }}
          onClick={(e) => {
            if (pressedBackdrop.current && e.target === e.currentTarget) close();
            pressedBackdrop.current = false;
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="fbw-title"
            className="relative w-full max-w-md rounded-lg bg-creme p-6 shadow-xl"
          >
            <button
              type="button"
              onClick={close}
              aria-label="Fermer"
              className="absolute right-3 top-2 text-2xl leading-none text-gris hover:text-encre"
            >
              ×
            </button>

            {status === "success" ? (
              <div ref={successRef} tabIndex={-1} role="status" className="text-center outline-none">
                <p className="text-3xl text-marine" aria-hidden="true">✓</p>
                <h3 id="fbw-title" className="mt-2 font-[family-name:var(--font-display)] text-2xl">
                  Merci !
                </h3>
                <p className="mt-1 text-sm text-gris">Votre commentaire a bien été enregistré.</p>
                <button
                  type="button"
                  onClick={close}
                  className="mt-4 rounded bg-marine px-4 py-2 text-sm text-creme hover:bg-rouge"
                >
                  Fermer
                </button>
              </div>
            ) : (
              <form onSubmit={submit} noValidate>
                <h3 id="fbw-title" className="font-[family-name:var(--font-display)] text-2xl">
                  Votre avis
                </h3>
                <p className="mb-4 text-sm text-gris">
                  Commentaires, questions, erreurs repérées — tout est utile.
                </p>

                <label className="block text-sm">
                  Message <span className="text-rouge">*</span>
                  <textarea
                    ref={textareaRef}
                    value={message}
                    onChange={(e) => setMessage(e.target.value)}
                    placeholder="Votre commentaire…"
                    maxLength={2000}
                    rows={4}
                    required
                    disabled={status === "loading"}
                    className={field}
                  />
                </label>

                <label className="mt-3 block text-sm">
                  Nom <span className="text-gris">(optionnel)</span>
                  <input
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    maxLength={100}
                    disabled={status === "loading"}
                    className={field}
                  />
                </label>

                <label className="mt-3 block text-sm">
                  Email <span className="text-gris">(optionnel, pour être tenu informé)</span>
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    maxLength={254}
                    placeholder="votre@email.fr"
                    disabled={status === "loading"}
                    className={field}
                  />
                </label>

                {/* Honeypot: hidden from people and screen readers. */}
                <input
                  type="text"
                  value={honeypot}
                  onChange={(e) => setHoneypot(e.target.value)}
                  tabIndex={-1}
                  autoComplete="off"
                  aria-hidden="true"
                  className="absolute -left-[9999px] h-px w-px opacity-0"
                />

                {status === "error" && (
                  <p className="mt-3 text-sm text-rouge" role="alert">
                    Une erreur s’est produite. Réessayez dans un instant.
                  </p>
                )}

                <button
                  type="submit"
                  disabled={!message.trim() || status === "loading"}
                  className="mt-4 w-full rounded bg-marine px-4 py-2 text-sm text-creme hover:bg-rouge disabled:opacity-50"
                >
                  {status === "loading" ? "Envoi…" : "Envoyer"}
                </button>
              </form>
            )}
          </div>
        </div>
      )}
    </>
  );
}
