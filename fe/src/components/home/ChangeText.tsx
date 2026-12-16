import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import { cn } from "../../lib/cn";
import { ChangeTone } from "../../utils/financialOverview";

const toneClass: Record<ChangeTone, string> = {
	good: "text-success",
	bad: "text-danger",
	neutral: "text-muted",
};

interface Props {
	text: string;
	tone: ChangeTone;
	direction: "up" | "down" | "flat";
	className?: string;
}

/** "↗ +₹3,000 (+8.6%)" on a card - green when good, red when bad. */
export function ChangeText({ text, tone, direction, className }: Props) {
	const Icon = direction === "up" ? ArrowUpRight : direction === "down" ? ArrowDownRight : Minus;
	return (
		<span
			data-testid='change-indicator'
			data-tone={tone}
			className={cn("num sensitive inline-flex items-center gap-0.5 whitespace-nowrap text-xs font-semibold", toneClass[tone], className)}
		>
			<Icon
				size={13}
				aria-hidden
			/>
			{text}
		</span>
	);
}

export default ChangeText;
