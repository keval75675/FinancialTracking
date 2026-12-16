import { forwardRef, InputHTMLAttributes, ReactNode, TextareaHTMLAttributes } from "react";
import { cn } from "../../lib/cn";

/** shared look of text inputs, selects and textareas */
export const fieldClass = (invalid?: boolean) =>
	cn(
		"w-full rounded-xl border bg-surface text-[15px] text-fg shadow-sm transition placeholder:text-subtle md:text-sm",
		"focus:border-primary focus:outline-none focus:ring-4 focus:ring-primary/15",
		"disabled:cursor-not-allowed disabled:bg-surface-2 disabled:text-muted",
		invalid ? "border-danger focus:border-danger focus:ring-danger/15" : "border-border",
	);

export interface InputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "size"> {
	leftIcon?: ReactNode;
	/** element inside the right edge (unit, button, clear) */
	rightSlot?: ReactNode;
	invalid?: boolean;
	inputClassName?: string;
}

/** Text input - 44 px tall on phones, 40 px on desktop. */
export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
	{ leftIcon, rightSlot, invalid, className, inputClassName, ...rest },
	ref,
) {
	return (
		<div className={cn("relative", className)}>
			{leftIcon && <span className='pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-subtle'>{leftIcon}</span>}
			<input
				ref={ref}
				aria-invalid={invalid || rest["aria-invalid"] || undefined}
				className={cn(fieldClass(invalid), "h-11 px-3.5 md:h-10", leftIcon && "pl-10", rightSlot && "pr-11", inputClassName)}
				{...rest}
			/>
			{rightSlot && <span className='absolute right-2 top-1/2 -translate-y-1/2'>{rightSlot}</span>}
		</div>
	);
});

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
	invalid?: boolean;
}

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(function Textarea({ invalid, className, rows = 3, ...rest }, ref) {
	return (
		<textarea
			ref={ref}
			rows={rows}
			aria-invalid={invalid || rest["aria-invalid"] || undefined}
			className={cn(fieldClass(invalid), "px-3.5 py-2.5", className)}
			{...rest}
		/>
	);
});

export default Input;
