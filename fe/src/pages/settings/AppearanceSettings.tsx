import { DisplaySettings, ModeSetting, PaletteSetting } from "../../components/shell/AppearancePanel";
import { SettingsCard, SettingsLayout } from "../../components/settings/SettingsLayout";

/** Settings → Appearance: mode, colour palette and display - saved in this browser, applied at once. */
export default function AppearanceSettings() {
	return (
		<SettingsLayout
			section='appearance'
			description='Mode, colour palette and display'
		>
			<SettingsCard
				title='Mode'
				description='Light, dark or follow your device'
			>
				<ModeSetting />
			</SettingsCard>
			<SettingsCard
				title='Colour palette'
				description='Changes the header gradient, buttons, charts and account cards'
			>
				<PaletteSetting className='grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-7' />
			</SettingsCard>
			<SettingsCard
				title='Display'
				description='Saved in this browser'
			>
				<DisplaySettings />
			</SettingsCard>
		</SettingsLayout>
	);
}
