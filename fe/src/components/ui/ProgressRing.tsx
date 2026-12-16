import { ReactNode } from "react";
import { cn } from "../../lib/cn";
import { AnyTone, strokeTone } from "./tone";

interface Props {
	value: number | null | undefined;
	tone?: AnyTone;
	/** diameter in px */
	size?: number;
	/** ring thickness in px */
	thickness?: number;
	/** centre content; default: the rounded percentage */
	children?: ReactNode;
	label?: string;
	className?: string;
	/** track colour class (default surface-2); e.g. "stroke-white/20" on the hero band */
	trackClassName?: string;
}

/** Circular progress (budget used, loan repaid, FD maturity). */
export function ProgressRing({
	value,
	tone = "primary",
	size = 64,
	thickness = 7,
	children,
	label,
	className,
	trackClassName = "stroke-surface-2",
}: Props) {
	const raw = Number(value) || 0;
	const pct = Math.max(0, Math.min(100, raw));
	const r = (size - thickness) / 2;
	const circumference = 2 * Math.PI * r;
	return (
		<div
			role='progressbar'
			aria-label={label}
			aria-valuenow={Math.round(raw)}
			aria-valuemin={0}
			aria-valuemax={100}
			data-tone={tone}
			className={cn("relative inline-grid shrink-0 place-items-center", className)}
			style={{ width: size, height: size }}
		>
			<svg
				width={size}
				height={size}
				viewBox={`0 0 ${size} ${size}`}
				className='-rotate-90'
				aria-hidden
			>
				<circle
					cx={size / 2}
					cy={size / 2}
					r={r}
					fill='none'
					strokeWidth={thickness}
					className={trackClassName}
				/>
				<circle
					cx={size / 2}
					cy={size / 2}
					r={r}
					fill='none'
					strokeWidth={thickness}
					strokeLinecap='round'
					strokeDasharray={`${(pct / 100) * circumference} ${circumference}`}
					className={cn("transition-[stroke-dasharray] duration-500", strokeTone[tone])}
				/>
			</svg>
			<span className='num absolute text-xs font-bold'>{children ?? `${Math.round(raw)}%`}</span>
		</div>
	);
}

export default ProgressRing;
