import { FormEvent, ReactNode, useId } from "react";
import { Button } from "./Button";
import { ResponsiveDialog } from "./ResponsiveDialog";

interface Props {
	open: boolean;
	title: string;
	description?: ReactNode;
	saving?: boolean;
	submitLabel?: string;
	onClose: () => void;
	/** called on Save / Enter */
	onSubmit: () => void;
	children: ReactNode;
	"data-testid"?: string;
}

/** A small add / edit form: dialog on desktop, bottom sheet on phones, Save + Cancel in a sticky footer. */
export function FormDialog({ open, title, description, saving, submitLabel = "Save", onClose, onSubmit, children, ...rest }: Props) {
	const formId = useId();
	const submit = (e: FormEvent) => {
		e.preventDefault();
		onSubmit();
	};

	return (
		<ResponsiveDialog
			open={open}
			onOpenChange={(next) => {
				if (!next) onClose();
			}}
			title={title}
			description={description}
			size='lg'
			data-testid={rest["data-testid"]}
			footer={
				<div className='flex justify-end gap-2'>
					<Button
						variant='secondary'
						onClick={onClose}
					>
						Cancel
					</Button>
					<Button
						type='submit'
						form={formId}
						loading={saving}
					>
						{submitLabel}
					</Button>
				</div>
			}
		>
			<form
				id={formId}
				noValidate
				onSubmit={submit}
				className='space-y-4'
			>
				{children}
			</form>
		</ResponsiveDialog>
	);
}

export default FormDialog;
