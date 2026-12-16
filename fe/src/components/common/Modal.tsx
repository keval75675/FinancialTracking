import { ReactNode } from "react";
import { DialogSize, ResponsiveDialog } from "../ui/ResponsiveDialog";

type ModalSize = DialogSize;

interface ModalProps {
	isOpen: boolean;
	title?: string;
	size?: ModalSize;
	closeOnOverlay?: boolean;
	closeOnEscape?: boolean;
	showCloseButton?: boolean;
	children: ReactNode;
	footer?: ReactNode;
	onClose: () => void;
}

/**
 * Compatibility wrapper - keeps the old Modal API for the existing callers while rendering the new
 * ResponsiveDialog (centred dialog on desktop, bottom sheet on phones, focus trap, Esc, scroll lock).
 * The callers' children and footer bring their own padding, so no extra padding is added here.
 * New code should use components/ui/ResponsiveDialog directly.
 */
export default function Modal({
	isOpen,
	title,
	size = "lg",
	closeOnOverlay = true,
	closeOnEscape = true,
	showCloseButton = true,
	children,
	footer,
	onClose,
}: ModalProps) {
	return (
		<ResponsiveDialog
			open={isOpen}
			onOpenChange={(open) => {
				if (!open) onClose();
			}}
			title={title}
			size={size}
			closeOnOverlay={closeOnOverlay}
			closeOnEscape={closeOnEscape}
			showCloseButton={showCloseButton}
			footer={footer}
			bodyClassName=''
			footerClassName=''
		>
			{children}
		</ResponsiveDialog>
	);
}
