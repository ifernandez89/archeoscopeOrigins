import test from 'node:test';
import assert from 'node:assert/strict';
import {
  encodeHeightByte,
  decodeHeightByte,
  renderWaterFrame,
} from '../../pages/rising_water.mjs';

test('height byte encoding round-trips within ~1.5 cm across 2.70..6.13 m', () => {
  for (const h of [2.70, 3.50, 4.70, 5.00, 5.71, 6.13]) {
    const b = encodeHeightByte(h, 2.70, 6.13);
    assert(b >= 1 && b <= 255);
    const back = decodeHeightByte(b, 2.70, 6.13);
    assert(Math.abs(back - h) < 0.02, `expected ~${h}, got ${back}`);
  }
  assert(Number.isNaN(decodeHeightByte(0, 2.70, 6.13)));
});

test('renderWaterFrame rises monotonically as river height climbs and separates turbidity + canopy', () => {
  // 4 pixels:
  // 0: permanent river (2.70 m), high turbidity sediment (240), open water
  // 1: floodplain low (4.50 m), clear lagoon (20), open water
  // 2: island under-canopy saturated (5.50 m), mid turbidity (130), canopy flag (200)
  // 3: high bluff (alpha = 0, never floods)
  const src = new Uint8ClampedArray([
    encodeHeightByte(2.70, 2.70, 6.13), 240, 0, 255,
    encodeHeightByte(4.50, 2.70, 6.13), 20, 0, 255,
    encodeHeightByte(5.50, 2.70, 6.13), 130, 200, 255,
    0, 0, 0, 0,
  ]);
  const out = new Uint8ClampedArray(16);

  const s300 = renderWaterFrame(src, out, 4, 1, 3.00, 2.70, 6.13, { style: 'natural' });
  assert.equal(s300.wetPixels, 1);
  assert.equal(s300.openPixels, 1);
  assert.equal(s300.canopyPixels, 0);
  assert(out[3] > 180);
  assert.equal(out[7], 0);
  // High turbidity Paraná water is warm ochre (R > B)
  assert(out[0] > out[2]);

  const s480 = renderWaterFrame(src, out, 4, 1, 4.80, 2.70, 6.13, { style: 'natural' });
  assert.equal(s480.wetPixels, 2);
  // Low turbidity lagoon pixel 1 is teal/blue (B > R)
  assert(out[6] > out[4]);

  const s571 = renderWaterFrame(src, out, 4, 1, 5.71, 2.70, 6.13, { style: 'natural' });
  assert.equal(s571.wetPixels, 3);
  assert.equal(s571.openPixels, 2);
  assert.equal(s571.canopyPixels, 1);
  // Bluff pixel 3 never lights up
  assert.equal(out[15], 0);

  // Turbidity mode preserves exact flooded count while shifting colors
  const sTurb = renderWaterFrame(src, out, 4, 1, 5.71, 2.70, 6.13, { style: 'turbidity' });
  assert.equal(sTurb.wetPixels, 3);
  assert(out[0] > out[2]); // turbid channel warm amber/ochre
  assert(out[6] > out[4]); // clear lagoon blue
});
