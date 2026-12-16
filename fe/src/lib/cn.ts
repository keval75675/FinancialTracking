import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

/** tailwind-merge that knows our token names (so `text-muted` and `text-sm` are not treated as the same group). */
const twMerge = extendTailwindMerge({
	extend: {
		theme: {
			colors: [
				"bg",
				"surface",
				"surface-2",
				"border",
				"fg",
				"muted",
				"subtle",
				"primary",
				"primary-fg",
				"success",
				"danger",
				"warning",
				"info",
			],
		},
		classGroups: {
			"font-family": [{ font: ["sans", "display"] }],
		},
	},
});

/** Joins class names (conditionals allowed) and lets later Tailwind classes win: cn("px-4", big && "px-6"). */
export function cn(...inputs: ClassValue[]) {
	return twMerge(clsx(inputs));
}
