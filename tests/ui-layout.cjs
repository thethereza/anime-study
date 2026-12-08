// Optional browser check. Provide Playwright through NODE_PATH and run against
// an isolated development instance. No conversions or account changes are made.
const {chromium} = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const base = process.env.ANIME_TEST_URL || 'http://127.0.0.1:8082';
const output = process.env.ANIME_UI_ARTIFACTS || '/tmp/anime-study-ui';
fs.mkdirSync(output, {recursive:true});

(async () => {
  const browser = await chromium.launch({
    headless:process.env.PW_HEADED !== '1',
    ...(process.env.PW_EXECUTABLE ? {executablePath:process.env.PW_EXECUTABLE} : {}),
    args:['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage'],
  });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.setDefaultTimeout(15000);
    for (const [width, height] of [[1440,1000],[1280,900],[900,900],[390,844]]) {
      await page.setViewportSize({width,height});
      await page.goto(base, {waitUntil:'domcontentloaded'});
      await page.locator('#provider').waitFor();
      assert(await page.locator('#processing-title').isVisible());
      assert(await page.locator('#ai-title').isVisible());
      assert.equal(await page.locator('.ai-settings select[name=model]:enabled').count(),1);
      const boxes = await page.evaluate(() => {
        const rect = selector => {
          const b = document.querySelector(selector).getBoundingClientRect();
          return {x:b.x,y:b.y,width:b.width,right:b.right,bottom:b.bottom};
        };
        return {processing:rect('.processing-settings'), ai:rect('.ai-settings'),
          library:rect('.library-card'), viewport:innerWidth,
          document:document.documentElement.scrollWidth};
      });
      assert(boxes.document <= width, `Page overflow at ${width}: ${JSON.stringify(boxes)}`);
      assert(boxes.library.y >= Math.max(boxes.ai.bottom,boxes.processing.bottom), 'Library overlaps settings');
      if(width>800) assert(Math.abs(boxes.processing.y-boxes.ai.y)<2, 'Settings should sit alongside');
      else assert(boxes.ai.y >= boxes.processing.bottom, 'Settings should stack');
      assert(boxes.library.width > width*.85,'Library should use the available width');
      await page.locator('#region-help').click();
      assert(await page.locator('#region-instructions').isVisible());
      await page.locator('#region-help').click();
      assert(!(await page.locator('#region-instructions').isVisible()));
      await page.screenshot({path:`${output}/layout-${width}.png`});
      console.log(`Layout ${width}×${height}: no page overflow or card overlaps`);
    }
    await page.setViewportSize({width:1440,height:1000});
    await page.goto(base, {waitUntil:'domcontentloaded'});
    await page.locator('#provider').selectOption('claude');
    assert(await page.locator('[data-provider-config=claude]').isVisible());
    assert(!(await page.locator('[data-provider-config=codex]').isVisible()));
    assert(await page.locator('[data-model-provider=claude] select').isEnabled());
    assert(!(await page.locator('[data-model-provider=codex] select').isEnabled()));
    const key = page.locator('[data-provider-config=claude] details');
    await key.locator('summary').click();
    assert(await key.locator('input[name=key]').isVisible());
    await page.screenshot({path:`${output}/claude-settings.png`});
    await page.locator('#provider').selectOption('codex');
    const checkboxes = page.locator('input[name=files]');
    assert(await checkboxes.count()>0,'Use a media library with at least one video');
    assert(await page.locator('#process').isDisabled());
    await checkboxes.first().check();
    assert.match(await page.locator('#selection-summary').innerText(),/1 video selected/);
    assert.equal(await page.locator('#process').innerText(),'Process selected (1)');
    assert(await page.locator('#process').isEnabled());
    const settings = await page.locator('#batch').evaluate(form=>[...new FormData(form).entries()]);
    for(const name of ['provider','model','whisper_model','mode','layout','roi','hz','files'])
      assert.equal(settings.filter(([key])=>key===name).length,1, `Expected one submitted ${name}`);
    await checkboxes.first().uncheck();
    await page.locator('#pick').check();
    assert(await checkboxes.evaluateAll(inputs=>inputs.every(i=>i.checked === (i.dataset.study==='pending'))));
    await page.locator('#pick').uncheck();
    // Exercise real frame capture and the selected audio-track preview URL.
    const row = page.locator('tr[data-source]').first();
    await row.locator('[data-preview-frames]').click();
    await page.waitForFunction(()=>document.querySelectorAll('#preview-frames img').length===3,null,{timeout:45000});
    await page.waitForFunction(()=>[...document.querySelectorAll('#preview-frames img')].every(i=>i.complete&&i.naturalWidth>0));
    const frames = await page.locator('#preview-frames img').evaluateAll(images=>images.map(i=>({y:i.getBoundingClientRect().y,width:i.getBoundingClientRect().width})));
    assert(frames.every(i=>i.width>0&&i.y===frames[0].y));
    await page.screenshot({path:`${output}/frame-preview.png`});
    await page.locator('#frames-dialog button').click();
    const tracks = row.locator('[data-track]');
    const last = await tracks.locator('option').last().getAttribute('value');
    await tracks.selectOption(last);
    // Avoid starting the stream; assert the selected track is sent by the UI.
    await page.route('**/preview-video?*',route=>route.abort());
    await row.locator('[data-preview-video]').click();
    assert(await page.locator('#video-dialog').evaluate(d=>d.open));
    const preview = new URL(await page.locator('#preview-player').getAttribute('src'),base);
    assert.equal(preview.searchParams.get('track'),last);
    await page.locator('#play-position').fill('2');
    await page.locator('#play-position').dispatchEvent('change');
    assert.equal(new URL(await page.locator('#preview-player').getAttribute('src'),base).searchParams.get('start'),'2');
    await page.locator('#video-dialog button').first().click();
    // Existing-output confirmation: cancel before any job can be queued.
    const existing = page.locator('input[name=files][data-study=done]').first();
    if(await existing.count()) {
      await existing.check();
      const before = await (await page.request.get(`${base}/jobs`)).json();
      await page.locator('#process').click();
      await page.getByRole('heading',{name:'Overwrite existing outputs?'}).waitFor();
      assert.equal(await page.locator('input[name=files]').count(),1);
      await page.screenshot({path:`${output}/overwrite-confirmation.png`});
      await page.getByRole('link',{name:'Cancel',exact:true}).click();
      const after = await (await page.request.get(`${base}/jobs`)).json();
      assert.deepEqual(after.jobs.map(j=>j.id),before.jobs.map(j=>j.id));
    }
    assert.deepEqual(errors,[]);
    console.log('Provider/key controls, selection, form values, real 3-frame capture, audio/seek controls, overwrite/cancel: passed');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
