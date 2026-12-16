import { useState } from "react";

interface Props {
	value: any;
	onSave: (value: any) => Promise<void>;
}

export default function EditableCell({ value, onSave }: Props) {
	const [editing, setEditing] = useState(false);

	const [localValue, setLocalValue] = useState(value);

	const save = async () => {
		if (localValue !== value) {
			await onSave(localValue);
		}

		setEditing(false);
	};

	if (editing) {
		return (
			<input
				autoFocus
				value={localValue}
				onChange={(e) => setLocalValue(e.target.value)}
				onBlur={save}
				onKeyDown={(e) => {
					if (e.key === "Enter") save();
					if (e.key === "Escape") setEditing(false);
				}}
				className='border rounded px-2 py-1 w-full'
			/>
		);
	}

	return (
		<div
			className='cursor-pointer'
			onDoubleClick={() => setEditing(true)}
		>
			{value}
		</div>
	);
}
