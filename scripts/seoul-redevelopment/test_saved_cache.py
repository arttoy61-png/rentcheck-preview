"""Consumer compatibility tests. Coordinates below are from public evidence."""
import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import import_isolated_feed as importer
from test_isolated_feed import fixture, SERVICES

NOW=datetime(2026,11,4,tzinfo=timezone.utc)

def saved_fixture():
    data=fixture()
    data['meta']['source_checked_at']=NOW.isoformat()
    row=data['rows'][0]
    row.update(lawd_cd='11500',gu_name='강서구',complex_id='11500-one',
               address='서울특별시 강서구 마곡동 741',lat=37.563954,lng=126.819605,
               coordinate_basis=importer.CACHE_BASIS,
               coordinate_source=importer.CACHE_SOURCE,coordinate_checked_at=None,
               coordinate_cache_recorded_at=importer.CACHE_RECORDED_AT)
    data['district_counts']['11500']=copy.deepcopy(data['district_counts']['11110'])
    data['district_counts']['11110']={service:{} for service in SERVICES}
    return data

class SavedCacheTests(unittest.TestCase):
    def test_public_reference_digest_and_membership(self):
        points=importer.public_coordinate_reference()
        self.assertEqual(len(points),6578)
        self.assertEqual(points['화곡동 400-5'],[37.539428,126.841004])
        self.assertEqual(points['마곡동 741'],[37.563954,126.819605])

    def test_reviewed_additions_exact_and_changed_pair_rejected(self):
        for address, point in [
            ('방화동 583-50', [37.568908,126.809526]), ('등촌동 515-15',[37.546217,126.858272]),
            ('화곡동 1053-17', [37.543572,126.839733]), ('화곡동 352-13', [37.535453,126.842232]),
            ('화곡동 167-8', [37.536113,126.852851]), ('화곡동 160-17', [37.535667,126.852922]),
            ('화곡동 55-104', [37.542029,126.849494]), ('화곡동 871-25', [37.531724,126.852415]),
        ]:
            data=saved_fixture(); row=data['rows'][0]
            row.update(address='서울특별시 강서구 '+address, lat=point[0], lng=point[1])
            with self.subTest(address=address):
                self.assertIs(importer.validate(data, now=NOW),data)
                self.assertIsNone(row['coordinate_checked_at'])
                row['lat']+=0.000001
                with self.assertRaisesRegex(importer.FeedError,'saved_cache_public_coordinate_mismatch'):
                    importer.validate(data,now=NOW)

    def test_approved_saved_row_preserves_null_verification_date(self):
        data=saved_fixture()
        self.assertIsNone(importer.validate(data,now=NOW)['rows'][0]['coordinate_checked_at'])

    def test_reviewed_hwagok_address_is_exact_and_preserves_cache_provenance(self):
        data=saved_fixture()
        data['rows'][0].update(address='서울특별시 강서구 화곡동 400-5',
                               name='한울씨티빌',lat=37.539428,lng=126.841004)
        row=importer.validate(data,now=NOW)['rows'][0]
        self.assertIsNone(row['coordinate_checked_at'])
        self.assertEqual(row['coordinate_cache_recorded_at'],importer.CACHE_RECORDED_AT)
        for key in ['lat','lng']:
            changed=copy.deepcopy(data)
            changed['rows'][0][key]+=0.000001
            with self.subTest(key=key),self.assertRaisesRegex(importer.FeedError,'saved_cache_public_coordinate_mismatch'):
                importer.validate(changed,now=NOW)

    def test_old_row_contract_still_works(self):
        data=fixture();data['meta']['source_checked_at']=NOW.isoformat()
        self.assertIs(importer.validate(data,now=NOW),data)

    def test_unknown_or_missing_fields_rejected(self):
        for change in ['extra','missing']:
            data=saved_fixture()
            if change=='extra':data['rows'][0]['raw_record']={}
            else:del data['rows'][0]['coordinate_cache_recorded_at']
            with self.subTest(change=change),self.assertRaisesRegex(importer.FeedError,'unexpected_row_field'):
                importer.validate(data,now=NOW)

    def test_forged_provenance_rejected(self):
        for key,value in [('coordinate_source','Kakao'),('coordinate_checked_at','2026-10-19'),
                          ('coordinate_checked_at',''),('coordinate_cache_recorded_at','2026-10-20T00:00:00Z'),
                          ('coordinate_cache_recorded_at','2026-10-19T16:27:01')]:
            data=saved_fixture();data['rows'][0][key]=value
            with self.subTest(key=key,value=value),self.assertRaisesRegex(importer.FeedError,'saved_cache_provenance_mismatch'):
                importer.validate(data,now=NOW)

    def test_wrong_basis_cannot_claim_cache_fields(self):
        data=saved_fixture();data['rows'][0]['coordinate_basis']='other'
        with self.assertRaisesRegex(importer.FeedError,'unexpected_row_field'):importer.validate(data,now=NOW)

    def test_other_district_cannot_reuse_cache(self):
        data=saved_fixture();data['rows'][0].update(lawd_cd='11110',gu_name='종로구',complex_id='11110-one',address='서울특별시 종로구 마곡동 741')
        with self.assertRaisesRegex(importer.FeedError,'saved_cache_provenance_mismatch'):importer.validate(data,now=NOW)

    def test_address_prefix_mismatch_rejected(self):
        data=saved_fixture();data['rows'][0]['address']='서울특별시 종로구 마곡동 741'
        with self.assertRaisesRegex(importer.FeedError,'row_address_district_mismatch'):importer.validate(data,now=NOW)

    def test_unknown_address_and_changed_coordinates_rejected(self):
        for change in [{'address':'서울특별시 강서구 테스트동 999999'},{'lat':37.563955},{'lng':126.819606}]:
            data=saved_fixture();data['rows'][0].update(change)
            with self.subTest(change=change),self.assertRaisesRegex(importer.FeedError,'saved_cache_public_coordinate_mismatch'):
                importer.validate(data,now=NOW)

    def test_nonfinite_coordinate_still_rejected(self):
        for value in [float('nan'),float('inf'),True]:
            data=saved_fixture();data['rows'][0]['lat']=value
            with self.subTest(value=value),self.assertRaisesRegex(importer.FeedError,'invalid_numeric'):
                importer.validate(data,now=NOW)

    def test_cache_record_cannot_postdate_source(self):
        data=saved_fixture();data['meta']['source_checked_at']='2026-10-18T00:00:00Z'
        with self.assertRaisesRegex(importer.FeedError,'saved_cache_provenance_mismatch'):
            importer.validate(data,now=datetime(2026,10,18,tzinfo=timezone.utc))

    def test_null_date_on_ordinary_row_still_rejected(self):
        data=fixture();data['meta']['source_checked_at']=NOW.isoformat();data['rows'][0]['coordinate_checked_at']=None
        with self.assertRaisesRegex(importer.FeedError,'coordinate_evidence_missing'):importer.validate(data,now=NOW)

    def test_reference_tamper_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'reference.json';path.write_text('{"version":1,"points":{}}')
            with patch.object(importer,'PUBLIC_COORDINATES_PATH',path),self.assertRaisesRegex(importer.FeedError,'public_coordinate_reference_digest_mismatch'):
                importer.validate(saved_fixture(),now=NOW)

    def test_reference_missing_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(importer,'PUBLIC_COORDINATES_PATH',Path(tmp)/'missing'),self.assertRaisesRegex(importer.FeedError,'public_coordinate_reference_unavailable'):
                importer.validate(saved_fixture(),now=NOW)

    def test_failed_cache_import_preserves_last_good_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp);old=fixture();importer.atomic(directory/importer.NAMES[0],old)
            before=(directory/importer.NAMES[0]).read_bytes()
            data=saved_fixture();data['rows'][0]['lat']+=0.001
            files={importer.NAMES[0]:data,importer.NAMES[1]:{'state':'ready','last_good_source_at':NOW.isoformat()}}
            with patch.object(importer,'pinned_feed',return_value=('a'*40,files)):
                status=importer.run(directory,now=NOW)
            self.assertEqual(status['reason'],'saved_cache_public_coordinate_mismatch')
            self.assertTrue(status['kept_previous'])
            self.assertEqual((directory/importer.NAMES[0]).read_bytes(),before)

if __name__=='__main__':unittest.main()
