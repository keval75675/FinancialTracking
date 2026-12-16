import { HTMLAttributes, ReactNode } from "react";
import { CircleAlert, CircleCheck, Info, LucideIcon, TriangleAlert } from "lucide-react";
import { cn } from "../../lib/cn";
import { Tone } from "./tone";

type AlertTone = Exclude<Tone, "neutral" | "primary"> | "neutral";

interface Props extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
	tone?: AlertTone;
	title?: ReactNode;
	/** replaces the default icon of the tone; false = no icon */
	icon?: LucideIcon | false;
	/** buttons / links on the right */
	action?: ReactNode;
}

const tones: Record<AlertTone, { box: string; icon: LucideIcon }> = {
	info: { box: "border-info/25 bg-info/5 text-info", icon: Info },
	success: { box: "border-success/25 bg-success/5 text-success", icon: CircleCheck },
	warning: { box: "border-warning/25 bg-warning/5 text-warning", icon: TriangleAlert },
	danger: { box: "border-danger/25 bg-danger/5 text-danger", icon: CircleAlert },
	neutral: { box: "border-border bg-surface-2 text-muted", icon: Info },
};

/** Inline message inside a form or card: "Added automatically by …", "Invalid email or password". */
export function Alert({ tone = "info", title, icon, action, className, children, ...rest }: Props) {
	const Icon = icon === false ? null : icon || tones[tone].icon;
	return (
		<div
			data-tone={tone}
			className={cn("flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-[13px]", tones[tone].box, className)}
			{...rest}
		>
			{Icon && (
				<Icon
					size={16}
					aria-hidden
					className='mt-px shrink-0'
				/>
			)}
			<div className='min-w-0 flex-1 text-fg'>
				{title && <div className='font-semibold'>{title}</div>}
				{children && <div className={cn(title && "mt-0.5 text-muted")}>{children}</div>}
			</div>
			{action && <div className='shrink-0'>{action}</div>}
		</div>
	);
}

export default Alert;
