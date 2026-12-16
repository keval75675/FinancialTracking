// jest-dom adds custom jest matchers for asserting on DOM nodes.
// allows you to do things like:
// expect(element).toHaveTextContent(/react/i)
// learn more: https://github.com/testing-library/jest-dom
import '@testing-library/jest-dom';

// react-router v7 needs TextEncoder / TextDecoder which the jsdom
// environment bundled with react-scripts 5 (jest 27) does not provide.
import { TextDecoder, TextEncoder } from 'util';

if (typeof global.TextEncoder === 'undefined') {
  (global as any).TextEncoder = TextEncoder;
}
if (typeof global.TextDecoder === 'undefined') {
  (global as any).TextDecoder = TextDecoder;
}

// jsdom has no ResizeObserver; Radix popovers / menus (components/ui) and Recharts need one.
// Tests that need a specific behaviour can still replace it.
if (typeof (global as any).ResizeObserver === 'undefined') {
  (global as any).ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}

// jsdom (jest 27) does not expose the Web Crypto API, which the transaction
// grids use for client side row ids (crypto.randomUUID()).
if (typeof (global as any).crypto === 'undefined' || typeof (global as any).crypto.randomUUID !== 'function') {
  const { webcrypto } = require('crypto');
  (global as any).crypto = webcrypto;
}
