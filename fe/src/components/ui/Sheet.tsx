import { ReactNode } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { cn } from "../../lib/cn";

interface Props {
	open: boolean;
	onOpenChange: (open: boolean) => void;
	title: ReactNode;
	description?: ReactNode;
	children: ReactNode;
	footer?: ReactNode;
	/** bottom sheet (phones: filters, "More" menu) or a right-hand side panel (details on desktop) */
	side?: "bottom" | "right";
	className?: string;
	"data-testid"?: string;
}

/** Panel that slides in from the bottom or the right. */
export function Sheet({ open, onOpenChange, title, description, children, footer, side = "bottom", className, ...rest }: Props) {
	return (
		<DialogPrimitive.Root
			open={open}
			onOpenChange={onOpenChange}
		>
			<DialogPrimitive.Portal>
				<DialogPrimitive.Overlay className='fixed inset-0 z-50 animate-fade-in bg-hero-a/50' />
				<DialogPrimitive.Content
					data-testid={rest["data-testid"]}
					{...(description ? {} : { "aria-describedby": undefined })}
					className={cn(
						"fixed z-50 flex flex-col border-border bg-surface text-fg shadow-pop outline-none",
						side === "bottom"
							? "inset-x-0 bottom-0 max-h-[92dvh] animate-sheet-up rounded-t-sheet border-t pb-safe"
							: "inset-y-0 right-0 w-full max-w-md animate-fade-in border-l",
						className,
					)}
				>
					{side === "bottom" && (
						<span
							aria-hidden
							className='mx-auto mt-2.5 h-1.5 w-10 shrink-0 rounded-full bg-border'
						/>
					)}
					<div className='flex shrink-0 items-start justify-between gap-3 px-5 pb-2 pt-4'>
						<div className='min-w-0'>
							<DialogPrimitive.Title className='font-display text-lg font-semibold text-fg'>{title}</DialogPrimitive.Title>
							{description && (
								<DialogPrimitive.Description className='text-[13px] text-muted'>{description}</DialogPrimitive.Description>
							)}
						</div>
						<DialogPrimitive.Close
							aria-label='Close'
							className='grid h-10 w-10 place-items-center rounded-full bg-surface-2 text-muted hover:text-fg'
						>
							<X size={18} />
						</DialogPrimitive.Close>
					</div>
					<div className='min-h-0 flex-1 overflow-y-auto px-5 py-3'>{children}</div>
					{footer && <div className='shrink-0 border-t border-border px-5 py-3'>{footer}</div>}
				</DialogPrimitive.Content>
			</DialogPrimitive.Portal>
		</DialogPrimitive.Root>
	);
}

export default Sheet;
