import { useState } from "react";

interface Props {
	value: number;
	options: any[];
	onSave: (value: number) => Promise<void>;
	displayValue?: React.ReactNode;
}

export default function EditableSelect({ value, options, onSave, displayValue }: Props) {
	const [editing, setEditing] = useState(false);

	if (editing) {
		return (
			<select
				autoFocus
				value={value}
				onChange={async (e) => {
					await onSave(Number(e.target.value));

					setEditing(false);
				}}
				onBlur={() => setEditing(false)}
			>
				{options.map((x) => (
					<option
						key={x.id}
						value={x.id}
					>
						{x.name}
					</option>
				))}
			</select>
		);
	}

	return <div onDoubleClick={() => setEditing(true)}>{displayValue || options.find((x) => x.id === value)?.name}</div>;
}
