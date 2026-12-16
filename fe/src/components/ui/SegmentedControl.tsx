import { KeyboardEvent, ReactNode, useRef } from "react";
import { cn } from "../../lib/cn";

export interface SegmentOption<T extends string> {
	value: T;
	label: ReactNode;
	/** optional count shown after the label: "Active · 3" */
	count?: number;
	icon?: ReactNode;
	disabled?: boolean;
}

interface Props<T extends string> {
	options: SegmentOption<T>[];
	value: T;
	onChange: (value: T) => void;
	/** accessible name of the group */
	label: string;
	size?: "sm" | "md";
	fullWidth?: boolean;
	className?: string;
}

/**
 * A small set of mutually exclusive options (Active / Archived / All, 6M / 1Y). Radio-group semantics,
 * arrow keys move between options; the selected option has data-state="active".
 */
export function SegmentedControl<T extends string>({ options, value, onChange, label, size = "md", fullWidth, className }: Props<T>) {
	const refs = useRef<(HTMLButtonElement | null)[]>([]);
	const enabled = options.filter((o) => !o.disabled);

	const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
		const dir = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1 : event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 0;
		if (!dir) return;
		event.preventDefault();
		const current = enabled.findIndex((o) => o.value === options[index].value);
		const next = enabled[(current + dir + enabled.length) % enabled.length];
		onChange(next.value);
		refs.current[options.indexOf(next)]?.focus();
	};

	return (
		<div
			role='radiogroup'
			aria-label={label}
			className={cn("inline-flex items-center gap-1 rounded-xl bg-surface-2 p-1", fullWidth && "flex w-full", className)}
		>
			{options.map((option, index) => {
				const active = option.value === value;
				return (
					<button
						key={option.value}
						ref={(el) => {
							refs.current[index] = el;
						}}
						type='button'
						role='radio'
						aria-checked={active}
						data-state={active ? "active" : "inactive"}
						tabIndex={active ? 0 : -1}
						disabled={option.disabled}
						onClick={() => onChange(option.value)}
						onKeyDown={(e) => onKeyDown(e, index)}
						className={cn(
							"inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg font-semibold transition",
							size === "sm" ? "h-8 px-2.5 text-xs md:h-7" : "h-10 px-3.5 text-[13px] md:h-8",
							fullWidth && "flex-1",
							active ? "bg-surface text-fg shadow-sm" : "text-muted hover:text-fg",
							"focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-50",
						)}
					>
						{option.icon}
						{option.label}
						{option.count !== undefined && (
							<span className={cn("num text-[11px]", active ? "text-muted" : "text-subtle")}>· {option.count}</span>
						)}
					</button>
				);
			})}
		</div>
	);
}

export default SegmentedControl;
