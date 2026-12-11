// 이 파일을 복사해서 firebase-config.js 로 저장하고 값을 채운다.
// Firebase 콘솔 → 프로젝트 설정 → 일반 → 내 앱(웹 앱)에서 확인.
// 이 값들은 웹 앱 식별용(공개되는 값)이며 비밀키가 아니다. 데이터 보호는 firestore.rules 가 담당한다.
export const firebaseConfig = {
  apiKey: "",
  authDomain: "",
  projectId: "",
  storageBucket: "",
  messagingSenderId: "",
  appId: "",
};
// Firebase 콘솔 → 프로젝트 설정 → 클라우드 메시징 → 웹 푸시 인증서(키 쌍)의 '공개 키'
export const vapidKey = "";
