# 공공데이터 API 4종 메모 (2026-12-11 조사)

공식 = 공공데이터포털 해당 API 페이지에서 확인 / 참고 = 다른 개발자가 공개한 실사용 코드·기록(공식 아님, 0단계에서 확인 필요)

| 출처 | 요청 주소 | 기능 경로·파라미터 | 응답 | 호출 한도 |
| --- | --- | --- | --- | --- |
| 잡알리오 (15125273) | 공식 `https://apis.data.go.kr/1051000/recruitment` | 참고 `/list?resultType=json&ongoingYn=Y&numOfRows&pageNo`, 상세 `/detail?sn=` | 참고 JSON `{resultCode:200, totalCount, result:[…]}` 칸: `recrutPblntSn, instNm, recrutPbancTtl, ncsCdLst, ncsCdNmLst, workRgnNmLst, hireTypeNmLst, recrutSeNm, pbancBgngYmd, pbancEndYmd, srcUrl, aplyQlfcCn, prefCn` | 공식 개발계정 1,000회 |
| 클린아이 잡플러스 (15159757) | 공식 `https://apis.data.go.kr/B551982/openApiEmployInfo` | 참고 `/openXmlEmployInfo?type=xml&sidoCd=007015`(경남). 페이지 파라미터 없이 시도별 전체 | 공식 XML. 참고 칸: `NO, ENT_NAME, ENT_TITLE, SIDO_CD, LOCAL_NAME, WORK_PLACE('null' 글자), PUB_DATE, PUB_END_DATE(9999-09-09=상시), JOB_TYPE, EMPLOY_GB, YEARINCOME, DUTY_DETAIL, URL` | 공식 개발계정 10,000건 |
| 나라일터 (15156780) | 공식 `https://apis.data.go.kr/1760000/PblJobService` | 참고 `/getList?numOfRows&pageNo&Begin_de=YYYY-MM-DD&End_de=…` (키워드 파라미터는 무시된다는 기록), 상세 `/getItem?idx=` | 공식 XML. 참고 칸: `idx, title, insttname, areaname, regdate, enddate` | 공식 개발계정 10,000 |
| 경남 일자리정보 (15062884) | 공식 `https://apis.data.go.kr/6480000/gyeongnamwork` | 공식 `ServiceKey, pageNo, numOfRows`(필수), `title, resultType=json`(선택). **기능 경로 이름 미확인** → `GYEONGNAM_PATH` 변수로 조정 | 공식 `entid, title, contents, author, regDate` (+ resultCode 등) | 공식 페이지에 없음 |

공통: 공공데이터포털은 오류를 HTTP 200 + `returnReasonCode` 로 돌려주는 경우가 있어, 수집기는 응답 본문의 코드를 검사해 '실패'로 기록한다.

참고한 공개 자료(공식 아님): GitHub 공개 저장소 heripo-lab/heripo-research-radar, Lcjam/gongchae-bell, lhjunkr/public-data-site, kih0601-bit/Next-job, chan1098/jobalio.
