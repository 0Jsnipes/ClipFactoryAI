import assert from 'node:assert/strict';
import test from 'node:test';
import { requiredSourceSize } from '../src/source-proxy.js';

test('selected speaker fill retains enough source resolution for the face crop', () => {
  const result = requiredSourceSize({source: {width: 3840, height: 2160},
    clips: [{layout: 'fill', sourceStart: 0, sourceEnd: 90, trackedFaceIds: [1], cameraKeyframes: []}],
    faceTracks: [{id: 1, samples: [{frame: 30, h: 0.07}]}]});
  assert.equal(result?.height, 6400);
});
