import { Tooltip } from './Tooltip';

interface HelpIconProps {
  text: string;
}

export function HelpIcon({ text }: HelpIconProps) {
  return (
    <Tooltip text={text}>
      <span className="help-icon" aria-label="Help" tabIndex={0}>?</span>
    </Tooltip>
  );
}
