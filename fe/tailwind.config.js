/**
 * Tailwind config - semantic design tokens (values live in src/styles/tokens.css).
 * Use these names in components: bg-bg, bg-surface, bg-surface-2, border-border, text-fg, text-muted,
 * text-subtle, bg-primary, text-primary-fg, success / danger / warning / info, chart-1..6, hero-*.
 * The old palette classes (gray-*, slate-*, blue-*) keep working until every page is migrated.
 */
const token = (name) => `rgb(var(--${name}) / <alpha-value>)`;

/** @type {import('tailwindcss').Config} */
module.exports = {
	content: ["./src/**/*.{js,ts,jsx,tsx}"],
	darkMode: "class",
	theme: {
		extend: {
			colors: {
				bg: token("bg"),
				surface: { DEFAULT: token("surface"), 2: token("surface-2") },
				border: token("border"),
				fg: token("fg"),
				muted: token("muted"),
				subtle: token("subtle"),
				primary: { DEFAULT: token("primary"), fg: token("primary-fg") },
				success: token("success"),
				danger: token("danger"),
				warning: token("warning"),
				info: token("info"),
				chart: {
					1: token("chart-1"),
					2: token("chart-2"),
					3: token("chart-3"),
					4: token("chart-4"),
					5: token("chart-5"),
					6: token("chart-6"),
				},
				hero: {
					a: token("hero-a"),
					b: token("hero-b"),
					c: token("hero-c"),
					fg: token("hero-fg"),
					pos: token("hero-pos"),
					neg: token("hero-neg"),
				},
			},
			fontFamily: {
				sans: ['"Manrope Variable"', "Manrope", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
				display: ['"Sora Variable"', "Sora", '"Manrope Variable"', "ui-sans-serif", "system-ui", "sans-serif"],
			},
			// plain `border`, `divide-y` and `ring` use the tokens (follow dark mode)
			borderColor: { DEFAULT: token("border") },
			ringColor: { DEFAULT: token("primary") },
			borderRadius: {
				card: "20px",
				sheet: "28px",
			},
			boxShadow: {
				card: "0 8px 24px -12px rgb(13 27 52 / 0.18)",
				pop: "0 20px 40px -12px rgb(13 27 52 / 0.28), 0 4px 10px -4px rgb(13 27 52 / 0.1)",
			},
			spacing: {
				"row-y": "var(--row-py)",
				card: "var(--card-p)",
			},
			backgroundImage: {
				hero: "radial-gradient(120% 140% at 100% 0%, rgb(var(--hero-c)) 0%, rgb(var(--hero-b)) 45%, rgb(var(--hero-a)) 100%)",
				"hero-soft": "linear-gradient(135deg, rgb(var(--hero-a)), rgb(var(--hero-b)))",
			},
			keyframes: {
				"fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
				"sheet-up": { from: { transform: "translateY(24px)", opacity: "0" }, to: { transform: "translateY(0)", opacity: "1" } },
			},
			animation: {
				"fade-in": "fade-in 150ms ease-out",
				"sheet-up": "sheet-up 200ms ease-out",
			},
		},
	},
	plugins: [],
};
