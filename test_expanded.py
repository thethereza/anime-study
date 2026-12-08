import copy
import io
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest

from enrich import enrich, validate_analysis, SCHEMA, instruction
from expanded import ExpandedLayout
from media import probe,read
from render import render


def cue(number=1):
    return dict(id=number,start=.5,end=3,ja="はい",english="Yes.",
                groups=[dict(ja="はい",romaji="hai",gloss="yes")])


def answer(number=1):
    return dict(id=number,words=[dict(ja="はい",reading="hai",meaning="yes",group=1)],
                forms=[],roles=["response"],warning="")


class ExpandedTests(unittest.TestCase):
    def test_long_readings_fit_without_losing_spelling(self):
        for width in (960,1920):
            layout=ExpandedLayout(1280,720,width)
            for reading in ("kashikomarimashita","kashikomarimashitakara"):
                face,lines=layout.text(reading,218*layout.u,30,2,True)
                self.assertEqual("".join(line.removesuffix("-") for line in lines),reading)
                self.assertTrue(all(face.getlength(line)<=218*layout.u for line in lines))

    def test_oversized_cue_simplifies_only_its_display_and_records_warning(self):
        from expanded import render_expanded
        c=cue();c['word_analysis']=dict(words=[],forms=[dict(reading='too much '*400,meaning='')],roles=[])
        notes=[]
        latin=ExpandedLayout(1280,720).face
        with tempfile.TemporaryDirectory() as directory, \
             patch('expanded.probe',return_value=(1280,720,4)), \
             patch('expanded.subprocess.check_output',return_value=b'{"streams":[]}'), \
             patch('expanded.encode_progress') as encoder:
            render_expanded('input.mp4',[c],Path(directory)/'out.mp4',latin=latin,warnings=notes)
        self.assertEqual(encoder.call_count,1)
        self.assertEqual(len(notes),1)
        self.assertIn('Cue 1: simplified display',notes[0])

    def test_geometry_and_transparent_picture(self):
        for sw,sh,width,expected in [(1280,720,1920,(1920,1080)),(852,480,1920,(1704,960))]:
            layout=ExpandedLayout(sw,sh,width)
            self.assertEqual((layout.width,layout.height),expected)
            self.assertEqual(layout.width*sh,layout.height*sw)
            c=cue();c['word_analysis']=validate_analysis(c,answer(),"study")
            image=layout.panel(c,layout.pages(c)[0])
            self.assertEqual(image.crop((0,0,layout.video_width,layout.video_height)).getchannel('A').getextrema(),(0,0))
            self.assertEqual(image.getpixel((layout.width-1,layout.height-1))[3],255)

    def test_words_preserve_negation_and_reading_mode(self):
        c=cue();c['ja']='忘れない';c['groups'][0].update(ja='忘れない',romaji='wasurenai')
        a=answer();a['words'][0].update(ja='忘れる',reading='wasureru')
        with self.assertRaisesRegex(ValueError,'reconstruct'):
            validate_analysis(c,a,'study')
        a['words'][0].update(ja='忘れない',reading='忘れない')
        with self.assertRaises(ValueError):validate_analysis(c,a,'study')
        c=cue();a=answer();a['words'][0]['reading']='hāi'
        validate_analysis(c,a,'study')
        with self.assertRaises(ValueError):validate_analysis(c,a,'study-pronunciation')

    def test_enrichment_is_cached_and_does_not_change_existing_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            original=[cue()];before=copy.deepcopy(original)
            with patch('enrich.codex_batch',return_value=[answer()]) as provider:
                result=enrich(original,'study','codex','model',directory,[],[])
                again=enrich(original,'study','codex','model',directory,[],[])
                self.assertEqual(provider.call_count,1)
                self.assertEqual(provider.call_args.kwargs['output_schema'],SCHEMA)
                self.assertEqual(result,again)
            self.assertEqual(original,before)
            self.assertEqual({k:v for k,v in result[0].items() if k!='word_analysis'},before[0])

    def test_one_invalid_cue_does_not_discard_good_analysis(self):
        with tempfile.TemporaryDirectory() as directory:
            bad=answer(2);bad['words'][0]['ja']='いいえ'
            notes=[]
            with patch('enrich.codex_batch',return_value=[answer(),bad]):
                result=enrich([cue(),cue(2)],'study','codex','m',directory,[],notes)
            self.assertIn('word_analysis',result[0]);self.assertNotIn('word_analysis',result[1])
            with patch('enrich.codex_batch',return_value=[answer(2)]) as provider:
                repaired=enrich([cue(),cue(2)],'study','codex','m',directory,[],[])
                self.assertEqual(provider.call_args.args[0]['targets'],[2])
                self.assertTrue(all('word_analysis' in c for c in repaired))
            self.assertTrue(notes)

    def test_long_word_lists_paginate_without_losing_words(self):
        layout=ExpandedLayout(1280,720)
        c=cue();c['word_analysis']=dict(words=[dict(reading=f'word{i}',meaning='a short meaning',group=1)
                                              for i in range(30)],forms=[],roles=['response'])
        pages=layout.pages(c)
        self.assertGreater(len(pages),1)
        self.assertEqual(sum(len(p[2]) for p in pages),30)
        for i,p in enumerate(pages):layout.panel(c,p,i,len(pages))

    def test_claude_accepts_word_analysis_schema(self):
        from batch import claude_batch
        response={'content':[dict(type='text',text=json.dumps({'answers':[answer()]}))],
                  'usage':{'input_tokens':12,'output_tokens':10}}
        with patch.dict('os.environ',{'ANTHROPIC_API_KEY':'test'}),patch('batch.urlopen') as request:
            request.return_value.__enter__.return_value=io.StringIO(json.dumps(response))
            result=claude_batch(dict(task='word_analysis',targets=[1]),'study',[],[],'m',
                                output_schema=SCHEMA,instruction=instruction('study'))
            body=json.loads(request.call_args.args[0].data)
            self.assertEqual(body['output_config']['format']['schema'],SCHEMA)
            self.assertEqual(result,[answer()])

    def test_real_expanded_render_preserves_video_shape_and_audio(self):
        root=Path(__file__).parent
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'expanded.mp4'
            render(str(root/'demo/input-en.mp4'),read(root/'demo/study-en.json'),output,
                   width=960,style='expanded',show_japanese=False)
            sw,sh,_=probe(root/'demo/input-en.mp4')
            ow,oh,_=probe(output)
            self.assertGreaterEqual(ow,960)
            self.assertEqual(ow*sh,oh*sw)
            import subprocess
            audio=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','a',
                '-show_entries','stream=codec_name','-of','json',str(output)]))
            self.assertEqual(audio['streams'][0]['codec_name'],'aac')
            with self.assertRaises(ValueError):
                render(str(root/'demo/input-en.mp4'),read(root/'demo/study-en.json'),output,
                       style='expanded',trim=.1)
            bad=read(root/'demo/study-en.json');bad[-1]['end']=1000
            with self.assertRaisesRegex(ValueError,'exceeds video'):
                render(str(root/'demo/input-en.mp4'),bad,output,style='expanded')
