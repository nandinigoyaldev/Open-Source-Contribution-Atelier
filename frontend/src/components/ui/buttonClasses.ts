/**
 * Hover, focus and disabled behaviour shared by every auth screen button. The pressed
 * state is not set here: styles.css already applies one to every button.
 */
const states =
  "inline-flex w-full cursor-pointer items-center justify-center transition-all duration-150 hover:brightness-95 focus:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 dark:focus-visible:ring-offset-slate-900 disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:brightness-100";

/** The thick bordered look of the sign up and reset password cards. */
const bordered =
  "gap-2 rounded-2xl border-4 border-black shadow-card-sm focus-visible:ring-black dark:focus-visible:ring-white";

const variants = {
  primary: `${bordered} bg-accent px-5 py-3 font-black uppercase text-black`,
  secondary: `${bordered} bg-white px-5 py-3 font-black uppercase text-black`,
  tinted: `${bordered} bg-primary px-5 py-3 font-black uppercase text-black`,
  provider: `${bordered} bg-white px-4 py-3 font-bold hover:bg-surface-low`,
  /** The login screen has its own flatter look. */
  workspace:
    "gap-2 rounded-lg bg-indigo-600 px-4 py-3 text-sm font-semibold text-white focus-visible:ring-indigo-500",
  workspaceOutline:
    "gap-2 rounded-lg border border-slate-300 px-3 py-2.5 text-sm font-medium text-slate-700 hover:border-indigo-300 hover:bg-indigo-50 focus-visible:ring-indigo-500 dark:border-slate-700 dark:text-slate-200 dark:hover:border-indigo-500/50 dark:hover:bg-indigo-500/10",
};

export type ButtonVariant = keyof typeof variants;

/** Class list for elements that should look like a button, such as a router Link. */
export function buttonClasses(
  variant: ButtonVariant = "primary",
  className = "",
) {
  return [states, variants[variant], className].filter(Boolean).join(" ");
}
