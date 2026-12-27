# UI locales

Each language is a TypeScript module in this folder exporting an object with the
same keys as `en.ts` (`en.ts` is the fallback/reference catalog).

To add a language (for example French):

1. Create `fr.ts` with `export const fr: Record<string, string> = { ... }`
   containing every key from `en.ts`.
2. Import it in `index.ts` and add an entry to `LANGUAGES`:

   ```ts
   fr: { label: "Français", locale: "fr-FR", messages: fr },
   ```

The settings selector, language detection, number/date formatting and the rest
of the app pick it up from that registry. The engine language is sent to the
backend automatically; its catalogs live in `core/locales/` (copy `en.json` to
`fr.json` and translate the values, keeping the same keys/placeholders).
