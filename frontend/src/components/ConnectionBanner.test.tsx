import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { ConnectionBanner } from './ConnectionBanner';

describe('ConnectionBanner', () => {
  it('renders nothing when connected', () => {
    const { container } = render(<ConnectionBanner status="connected" />);
    expect(container).toBeEmptyDOMElement();
  });

  it('shows a connecting banner while connecting', () => {
    render(<ConnectionBanner status="connecting" />);
    expect(screen.getByRole('status')).toHaveTextContent(/connecting to the server/i);
  });

  it('shows the banner while disconnected', () => {
    render(<ConnectionBanner status="disconnected" />);
    expect(screen.getByRole('status')).toHaveTextContent(/connection to the server lost/i);
  });
});
