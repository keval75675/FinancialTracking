import { ReactNode } from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { VisuallyHidden } from "@radix-ui/react-visually-hidden";
import { X } from "lucide-react";
import { cn } from "../../lib/cn";
import { useIsDesktop } from "../../hooks/useMediaQuery";

export type DialogSize = "sm" | "md" | "lg" | "xl" | "2xl" | "3xl" | "4xl" | "5xl" | "6xl" | "7xl" | "full";

const widths: Record<DialogSize, string> = {
	sm: "md:max-w-sm",
	md: "md:max-w-md",
	lg: "md:max-w-lg",
	xl: "md:max-w-xl",
	"2xl": "md:max-w-2xl",
	"3xl": "md:max-w-3xl",
	"4xl": "md:max-w-4xl",
	"5xl": "md:max-w-5xl",
	"6xl": "md:max-w-6xl",
	"7xl": "md:max-w-7xl",
	full: "md:max-w-[95vw]",
};

export interface ResponsiveDialogProps {
	open: boolean;
	onOpenChange: (open: boolean) => void;
	title?: ReactNode;
	description?: ReactNode;
	children: ReactNode;
	/** sticky action bar at the bottom */
	footer?: ReactNode;
	size?: DialogSize;
	/** below 768 px: "sheet" (bottom sheet, default) or keep a centred "dialog" */
	mobile?: "sheet" | "dialog";
	showCloseButton?: boolean;
	closeOnOverlay?: boolean;
	closeOnEscape?: boolean;
	/** "alertdialog" for confirmations */
	role?: "dialog" | "alertdialog";
	/** accessible name when there is no visible title */
	"aria-label"?: string;
	/** extra element in the header, left of the close button */
	headerExtra?: ReactNode;
	className?: string;
	/** default "px-6 py-4"; the legacy Modal wrapper passes "" (its children bring their own padding) */
	bodyClassName?: string;
	/** default "px-6 py-4" */
	footerClassName?: string;
	/** hide the default header (title still announced to screen readers) */
	hideHeader?: boolean;
	"data-testid"?: string;
}

/**
 * The app's dialog: centred on tablet / desktop, a bottom sheet on phones. Built on Radix Dialog
 * (focus trap, Esc, scroll lock, aria). Content is centred with flexbox - no transform - so older
 * modals that use `position: fixed` inside still cover the screen.
 */
export function ResponsiveDialog({
	open,
	onOpenChange,
	title,
	description,
	children,
	footer,
	size = "lg",
	mobile = "sheet",
	showCloseButton = true,
	closeOnOverlay = true,
	closeOnEscape = true,
	role = "dialog",
	headerExtra,
	className,
	bodyClassName = "px-6 py-4",
	footerClassName = "px-6 py-4",
	hideHeader,
	...rest
}: ResponsiveDialogProps) {
	const isDesktop = useIsDesktop();
	const sheet = !isDesktop && mobile === "sheet";
	const hasTitle = title !== undefined && title !== null && title !== "";

	return (
		<DialogPrimitive.Root
			open={open}
			onOpenChange={onOpenChange}
		>
			<DialogPrimitive.Portal>
				<DialogPrimitive.Overlay className='fixed inset-0 z-50 animate-fade-in bg-hero-a/50 backdrop-blur-[2px]' />
				<div className={cn("pointer-events-none fixed inset-0 z-50 flex justify-center", sheet ? "items-end" : "items-center p-3 md:p-4")}>
					<DialogPrimitive.Content
						role={role}
						aria-label={rest["aria-label"]}
						// no description: tell Radix explicitly (otherwise it warns about a missing Description)
						{...(description ? {} : { "aria-describedby": undefined })}
						data-testid={rest["data-testid"]}
						data-variant={sheet ? "sheet" : "dialog"}
						onPointerDownOutside={(e) => {
							if (!closeOnOverlay) e.preventDefault();
						}}
						onInteractOutside={(e) => {
							if (!closeOnOverlay) e.preventDefault();
						}}
						onEscapeKeyDown={(e) => {
							if (!closeOnEscape) e.preventDefault();
						}}
						className={cn(
							"pointer-events-auto flex w-full flex-col border border-border bg-surface text-fg shadow-pop outline-none",
							sheet
								? "max-h-[92dvh] animate-sheet-up rounded-t-sheet pb-safe"
								: cn("max-h-[92vh] animate-fade-in rounded-3xl md:max-h-[90vh]", widths[size]),
							className,
						)}
					>
						{sheet && (
							<span
								aria-hidden
								className='mx-auto mt-2.5 h-1.5 w-10 shrink-0 rounded-full bg-border'
							/>
						)}
						{hasTitle && !hideHeader ? (
							<div className='flex shrink-0 items-start justify-between gap-3 px-6 pb-2 pt-5'>
								<div className='min-w-0'>
									<DialogPrimitive.Title className='font-display text-lg font-semibold leading-snug text-fg'>
										{title}
									</DialogPrimitive.Title>
									{description && (
										<DialogPrimitive.Description className='mt-0.5 text-[13px] text-muted'>
											{description}
										</DialogPrimitive.Description>
									)}
								</div>
								<div className='flex shrink-0 items-center gap-1'>
									{headerExtra}
									{showCloseButton && (
										<DialogPrimitive.Close
											aria-label='Close'
											className='grid h-10 w-10 place-items-center rounded-full bg-surface-2 text-muted transition hover:text-fg md:h-9 md:w-9'
										>
											<X size={18} />
										</DialogPrimitive.Close>
									)}
								</div>
							</div>
						) : (
							<VisuallyHidden>
								<DialogPrimitive.Title>{hasTitle ? title : rest["aria-label"] || "Dialog"}</DialogPrimitive.Title>
								{description && <DialogPrimitive.Description>{description}</DialogPrimitive.Description>}
							</VisuallyHidden>
						)}
						<div className={cn("min-h-0 flex-1 overflow-y-auto", bodyClassName)}>{children}</div>
						{footer && <div className={cn("shrink-0 border-t border-border", footerClassName)}>{footer}</div>}
					</DialogPrimitive.Content>
				</div>
			</DialogPrimitive.Portal>
		</DialogPrimitive.Root>
	);
}

export default ResponsiveDialog;
