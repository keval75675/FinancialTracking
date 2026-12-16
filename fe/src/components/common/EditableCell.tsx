import { useEffect, useRef, useState } from "react";

interface Props {
	value: string | number;
	type?: "text" | "number";
	onSave: (value: any) => Promise<void>;
}

export default function EditableCell({ value, type = "text", onSave }: Props) {
	const [editing, setEditing] = useState(false);
	const [localValue, setLocalValue] = useState(value);
	const inputRef = useRef<HTMLInputElement>(null);

	useEffect(() => {
		setLocalValue(value);
	}, [value]);

	useEffect(() => {
		if (editing && inputRef.current) {
			inputRef.current.focus();
			inputRef.current.select();
		}
	}, [editing]);

	const save = async () => {
		if (localValue === value) {
			setEditing(false);
			return;
		}

		await onSave(localValue);
		setEditing(false);
	};

	const cancel = () => {
		setLocalValue(value);
		setEditing(false);
	};

	if (editing) {
		return (
			<input
				ref={inputRef}
				type={type}
				value={localValue}
				onChange={(e) => setLocalValue(e.target.value)}
				onBlur={save}
				onKeyDown={(e) => {
					if (e.key === "Enter") {
						save();
					}

					if (e.key === "Escape") {
						cancel();
					}
				}}
				className=' w-full border rounded px-2 py-1'
			/>
		);
	}

	return (
		<div
			onDoubleClick={() => setEditing(true)}
			className='min-h-[32px] cursor-pointer'
		>
			{value}
		</div>
	);
}
