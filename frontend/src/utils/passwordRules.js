// Same rule as the server (backend/config.py): length only, per NIST SP 800-63B.
export const PASSWORD_MIN = 15;
export const PASSWORD_MAX = 128;

export function passwordHint(pw) {
  if (pw.length < PASSWORD_MIN) return `Use at least ${PASSWORD_MIN} characters (${pw.length} so far).`;
  if (pw.length > PASSWORD_MAX) return `Use at most ${PASSWORD_MAX} characters.`;
  return "";
}

// Authenticator codes: keep digits only, at most 6.
export const cleanCode = (v) => v.replace(/\D/g, "").slice(0, 6);
