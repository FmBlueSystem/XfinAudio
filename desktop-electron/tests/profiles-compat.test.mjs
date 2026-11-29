import assert from 'node:assert/strict'; import test from 'node:test';
test('S13: unanalyzable status keeps the invariant; old cores still validate', async () => {
  const { profileStatus } = await import('../.out/renderer/profiles.js');
  const st = (p={}) => ({state:'partial',totalTracks:2,readyCount:1,spectralReadyCount:2,danceabilityReadyCount:2,edgeReadyCount:1,edgeNotApplicableCount:0,spectralPendingCount:0,danceabilityPendingCount:0,edgePendingCount:1,pendingCount:0,unanalyzableCount:1,failedCount:1,estimatedRemainingSeconds:5,...p});
  assert.equal(profileStatus(st()).unanalyzableCount, 1);
  assert.throws(() => profileStatus(st({ unanalyzableCount: 0 })));
  const { unanalyzableCount, ...legacy } = st({ pendingCount: 1 });
  assert.equal('unanalyzableCount' in profileStatus(legacy), false);
});
