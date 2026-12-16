import { LucideIcon } from "lucide-react";
import { cn } from "../../lib/cn";
import { AnyTone, softTone } from "./tone";

interface Props {
	icon: LucideIcon;
	tone?: AnyTone;
	size?: "sm" | "md" | "lg";
	shape?: "square" | "round";
	className?: string;
}

const sizes = { sm: "h-8 w-8", md: "h-10 w-10", lg: "h-12 w-12" };
const iconSizes = { sm: 15, md: 17, lg: 20 };

/** Tinted icon tile for categories, holdings and list rows. */
export function CategoryIcon({ icon: Icon, tone = "primary", size = "md", shape = "square", className }: Props) {
	return (
		<span
			aria-hidden
			className={cn(
				"inline-grid shrink-0 place-items-center",
				sizes[size],
				shape === "round" ? "rounded-full" : "rounded-xl",
				softTone[tone],
				className,
			)}
		>
			<Icon size={iconSizes[size]} />
		</span>
	);
}

export default CategoryIcon;
