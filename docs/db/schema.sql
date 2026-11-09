-- =====================================================================
-- A11y 협업 사이트 스키마: 실제 DB용 단일 파일 (MySQL 8.0+ / MariaDB 10.5+)
-- 이 파일 하나로 DB 생성부터 테이블·키·제약·시드까지 끝남
-- 주의: 맨 위 DROP DATABASE 때문에 기존 a11y 데이터는 지워짐
-- =====================================================================

DROP DATABASE IF EXISTS `a11y`;                                          -- 처음부터 다시 만들기
CREATE DATABASE `a11y` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;  -- 한글·이모지 안전
USE `a11y`;                                                              -- 이후 문장은 a11y DB에 적용

CREATE TABLE `users` (
  `user_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '사용자 ID',
  `email` VARCHAR(255) NOT NULL COMMENT '로그인 이메일(소문자로 저장)',
  `password_hash` VARCHAR(255) NULL COMMENT '비밀번호 해시(구글 전용 계정은 NULL)',
  `name` VARCHAR(50) NOT NULL COMMENT '표시 이름',
  `job_title` VARCHAR(50) NULL COMMENT '프로필 표시용 직함(자동 배정 기준은 team_members.work_role)',
  `profile_image_url` VARCHAR(500) NULL COMMENT '프로필 이미지 URL',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '가입일시',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '수정일시',
  PRIMARY KEY (`user_id`),
  CONSTRAINT `UQ_users_email` UNIQUE (`email`)  -- 이메일 중복 가입 방지
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `teams` (
  `team_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '팀 ID',
  `name` VARCHAR(100) NOT NULL COMMENT '팀 이름',
  `created_by` BIGINT NOT NULL COMMENT '팀 생성자',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '생성일시',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '수정일시',
  PRIMARY KEY (`team_id`),
  CONSTRAINT `FK_users_TO_teams_1` FOREIGN KEY (`created_by`) REFERENCES `users` (`user_id`)  -- users 참조 중이면 삭제 막음
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `projects` (
  `project_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '프로젝트 ID',
  `team_id` BIGINT NOT NULL COMMENT '소속 팀(팀 1 : 프로젝트 N)',
  `name` VARCHAR(100) NOT NULL COMMENT '프로젝트 이름(예: Web A 메인)',
  `base_url` VARCHAR(700) NOT NULL COMMENT '대표(메인) 페이지 URL',
  `created_by` BIGINT NOT NULL COMMENT '생성자',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '생성일시',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '수정일시',
  PRIMARY KEY (`project_id`),
  CONSTRAINT `FK_teams_TO_projects_1` FOREIGN KEY (`team_id`) REFERENCES `teams` (`team_id`) ON DELETE CASCADE,  -- teams 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_projects_1` FOREIGN KEY (`created_by`) REFERENCES `users` (`user_id`)  -- users 참조 중이면 삭제 막음
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `user_identities` (
  `identity_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '소셜 연동 ID',
  `user_id` BIGINT NOT NULL COMMENT '사용자 ID',
  `provider` VARCHAR(20) NOT NULL COMMENT '소셜 제공자(MVP: google)',
  `provider_user_id` VARCHAR(255) NOT NULL COMMENT '제공자 쪽 사용자 고유값(구글 sub)',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '연동일시',
  PRIMARY KEY (`identity_id`),
  CONSTRAINT `UQ_identity` UNIQUE (`provider`, `provider_user_id`),  -- 구글 계정 1개 = 유저 1명
  CONSTRAINT `FK_users_TO_user_identities_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE  -- users 삭제 시 함께 삭제
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `user_settings` (
  `user_id` BIGINT NOT NULL COMMENT '사용자 ID(1:1)',
  `wcag_standard` VARCHAR(20) NOT NULL DEFAULT 'wcag_2_1_aa' COMMENT '검사 기준: wcag_2_0_a | wcag_2_0_aa | wcag_2_1_a | wcag_2_1_aa | wcag_2_2_aa',
  `explain_role` VARCHAR(20) NOT NULL DEFAULT 'designer' COMMENT '결과 설명 방식: designer | developer',
  `overlay_default` BOOLEAN NOT NULL DEFAULT FALSE COMMENT '오버레이 기본으로 켜기',
  `rescan_alert` BOOLEAN NOT NULL DEFAULT TRUE COMMENT '페이지가 바뀌면 재검사 알림',
  `default_project_id` BIGINT NULL COMMENT '기본 프로젝트(검사 결과 저장 대상, NULL이면 내 보관함)',
  `notify_mention` BOOLEAN NOT NULL DEFAULT TRUE COMMENT '멘션 알림',
  `notify_resolved` BOOLEAN NOT NULL DEFAULT FALSE COMMENT '이슈 해결 알림',
  `notify_assigned` BOOLEAN NOT NULL DEFAULT TRUE COMMENT '할 일 배정·교환 요청 알림',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '수정일시',
  PRIMARY KEY (`user_id`),
  CONSTRAINT `FK_users_TO_user_settings_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE,  -- users 삭제 시 함께 삭제
  CONSTRAINT `FK_projects_TO_user_settings_1` FOREIGN KEY (`default_project_id`) REFERENCES `projects` (`project_id`) ON DELETE SET NULL  -- projects 삭제 시 NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `user_favorites` (
  `user_id` BIGINT NOT NULL COMMENT '즐겨찾기를 한 사용자',
  `favorite_user_id` BIGINT NOT NULL COMMENT '즐겨찾기된 팀원',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  PRIMARY KEY (`user_id`, `favorite_user_id`),
  CONSTRAINT `FK_users_TO_user_favorites_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE,  -- users 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_user_favorites_2` FOREIGN KEY (`favorite_user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE  -- users 삭제 시 함께 삭제
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `team_members` (
  `team_id` BIGINT NOT NULL COMMENT '팀 ID',
  `user_id` BIGINT NOT NULL COMMENT '사용자 ID',
  `permission_role` VARCHAR(20) NOT NULL DEFAULT 'member' COMMENT '권한: owner | admin | member',
  `work_role` VARCHAR(20) NULL COMMENT '이 팀에서의 직무: designer | developer | pm | qa (자동 배정 기준)',
  `joined_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '참여일시',
  PRIMARY KEY (`team_id`, `user_id`),
  CONSTRAINT `CK_tm_permission` CHECK (`permission_role` IN ('owner', 'admin', 'member')),  -- 팀 권한
  CONSTRAINT `CK_tm_work_role` CHECK (`work_role` IS NULL OR `work_role` IN ('designer', 'developer', 'pm', 'qa')),  -- 직무
  CONSTRAINT `FK_teams_TO_team_members_1` FOREIGN KEY (`team_id`) REFERENCES `teams` (`team_id`) ON DELETE CASCADE,  -- teams 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_team_members_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE  -- users 삭제 시 함께 삭제
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `team_invitations` (
  `invitation_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '초대 ID',
  `team_id` BIGINT NOT NULL COMMENT '초대한 팀',
  `project_id` BIGINT NULL COMMENT 'NULL=팀 초대, 값 있음=해당 프로젝트 게스트 초대',
  `email` VARCHAR(255) NOT NULL COMMENT '초대받는 이메일(소문자)',
  `permission_role` VARCHAR(20) NOT NULL DEFAULT 'member' COMMENT '수락 시 부여할 권한',
  `work_role` VARCHAR(20) NULL COMMENT '수락 시 부여할 직무',
  `token` CHAR(64) NOT NULL COMMENT '초대 링크 토큰(해시값 저장 권장)',
  `invited_by` BIGINT NOT NULL COMMENT '초대한 사람',
  `status` VARCHAR(10) NOT NULL DEFAULT 'pending' COMMENT 'pending | accepted | revoked | expired',
  `accepted_by` BIGINT NULL COMMENT '수락한 사용자(가입 후 연결)',
  `expires_at` DATETIME NOT NULL COMMENT '만료일시',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '생성일시',
  PRIMARY KEY (`invitation_id`),
  CONSTRAINT `UQ_invite_token` UNIQUE (`token`),  -- 초대 링크 유일
  CONSTRAINT `CK_inv_status` CHECK (`status` IN ('pending', 'accepted', 'revoked', 'expired')),  -- 초대 상태
  CONSTRAINT `FK_teams_TO_team_invitations_1` FOREIGN KEY (`team_id`) REFERENCES `teams` (`team_id`) ON DELETE CASCADE,  -- teams 삭제 시 함께 삭제
  CONSTRAINT `FK_projects_TO_team_invitations_1` FOREIGN KEY (`project_id`) REFERENCES `projects` (`project_id`) ON DELETE CASCADE,  -- projects 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_team_invitations_1` FOREIGN KEY (`invited_by`) REFERENCES `users` (`user_id`),  -- users 참조 중이면 삭제 막음
  CONSTRAINT `FK_users_TO_team_invitations_2` FOREIGN KEY (`accepted_by`) REFERENCES `users` (`user_id`) ON DELETE SET NULL  -- users 삭제 시 NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `project_members` (
  `project_id` BIGINT NOT NULL COMMENT '프로젝트 ID',
  `user_id` BIGINT NOT NULL COMMENT '외부 게스트(팀원이 아닌데 이 프로젝트만 접근)',
  `role` VARCHAR(20) NOT NULL DEFAULT 'viewer' COMMENT '게스트 권한: editor | viewer',
  `joined_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '참여일시',
  PRIMARY KEY (`project_id`, `user_id`),
  CONSTRAINT `CK_pm_role` CHECK (`role` IN ('editor', 'viewer')),  -- 게스트 권한
  CONSTRAINT `FK_projects_TO_project_members_1` FOREIGN KEY (`project_id`) REFERENCES `projects` (`project_id`) ON DELETE CASCADE,  -- projects 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_project_members_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE  -- users 삭제 시 함께 삭제
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `project_versions` (
  `version_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '버전 ID',
  `project_id` BIGINT NOT NULL COMMENT '프로젝트 ID',
  `version_no` INT NOT NULL COMMENT '프로젝트 내 버전 번호(1부터)',
  `created_by` BIGINT NOT NULL COMMENT '버전 생성자',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '생성일시',
  PRIMARY KEY (`version_id`),
  CONSTRAINT `UQ_version_no` UNIQUE (`project_id`, `version_no`),  -- 버전 번호 중복 방지
  CONSTRAINT `FK_projects_TO_project_versions_1` FOREIGN KEY (`project_id`) REFERENCES `projects` (`project_id`) ON DELETE CASCADE,  -- projects 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_project_versions_1` FOREIGN KEY (`created_by`) REFERENCES `users` (`user_id`)  -- users 참조 중이면 삭제 막음
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `project_pages` (
  `page_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '페이지 ID',
  `project_id` BIGINT NOT NULL COMMENT '프로젝트 ID',
  `url` VARCHAR(700) NOT NULL COMMENT '검사 대상 페이지 URL',
  `title` VARCHAR(255) NULL COMMENT '페이지 제목',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '등록일시',
  PRIMARY KEY (`page_id`),
  CONSTRAINT `UQ_page_url` UNIQUE (`project_id`, `url`),  -- 같은 URL 중복 등록 방지
  CONSTRAINT `FK_projects_TO_project_pages_1` FOREIGN KEY (`project_id`) REFERENCES `projects` (`project_id`) ON DELETE CASCADE  -- projects 삭제 시 함께 삭제
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `scans` (
  `scan_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '검사 ID',
  `version_id` BIGINT NULL COMMENT '버전 ID(미분류 검사면 NULL)',
  `page_id` BIGINT NULL COMMENT '페이지 ID(미분류 검사면 NULL)',
  `target_url` VARCHAR(700) NOT NULL COMMENT '검사한 실제 URL(분류 전에도 결과의 기준)',
  `status` VARCHAR(10) NOT NULL DEFAULT 'queued' COMMENT '검사 진행: queued | running | done | failed',
  `scanned_by` BIGINT NOT NULL COMMENT '검사 실행자(미분류일 때 소유자)',
  `wcag_standard` VARCHAR(20) NOT NULL COMMENT '검사 시점 기준(user_settings.wcag_standard와 같은 값 체계)',
  `viewport_width` INT NOT NULL COMMENT '검사 뷰포트 너비(px, 예: 1440)',
  `page_height` INT NULL COMMENT '전체 캡처 높이(px), 핀 좌표 비율 계산용',
  `screenshot_url` VARCHAR(500) NULL COMMENT '검사 시점 캡처 이미지 URL',
  `snapshot_url` VARCHAR(500) NULL COMMENT '페이지 사본(HTML+리소스 묶음) 저장 위치',
  `error_message` VARCHAR(500) NULL COMMENT '실패 사유',
  `scanned_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '검사일시',
  `filed_at` DATETIME NULL COMMENT '프로젝트로 분류된 시각',
  PRIMARY KEY (`scan_id`),
  CONSTRAINT `CK_scan_status` CHECK (`status` IN ('queued', 'running', 'done', 'failed')),  -- 검사 상태
  CONSTRAINT `FK_project_versions_TO_scans_1` FOREIGN KEY (`version_id`) REFERENCES `project_versions` (`version_id`) ON DELETE CASCADE,  -- project_versions 삭제 시 함께 삭제
  CONSTRAINT `FK_project_pages_TO_scans_1` FOREIGN KEY (`page_id`) REFERENCES `project_pages` (`page_id`) ON DELETE CASCADE,  -- project_pages 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_scans_1` FOREIGN KEY (`scanned_by`) REFERENCES `users` (`user_id`)  -- users 참조 중이면 삭제 막음
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `issues` (
  `issue_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '이슈 ID',
  `scan_id` BIGINT NOT NULL COMMENT '검사 ID',
  `issue_no` INT NOT NULL COMMENT '검사 내 이슈 번호(#1, #2 ...)',
  `rule_id` VARCHAR(100) NOT NULL COMMENT '검사 엔진 규칙 ID(예: color-contrast), 검사 시점 스냅샷',
  `category` VARCHAR(30) NOT NULL COMMENT '분류: color_contrast | alt_text | keyboard | form_label | other ...',
  `wcag_criterion` VARCHAR(20) NULL COMMENT 'WCAG 성공 기준(예: 1.4.3)',
  `severity` VARCHAR(10) NOT NULL COMMENT '심각도: critical | serious | moderate | minor',
  `title` VARCHAR(255) NOT NULL COMMENT '이슈 제목',
  `description` TEXT NOT NULL COMMENT '문제 설명',
  `fingerprint` VARCHAR(64) NULL COMMENT '버전 간 같은 문제 매칭용 해시(tasks와 연결 키)',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '생성일시',
  PRIMARY KEY (`issue_id`),
  CONSTRAINT `UQ_issue_no` UNIQUE (`scan_id`, `issue_no`),  -- 검사 내 #번호 유일
  CONSTRAINT `CK_issue_severity` CHECK (`severity` IN ('critical', 'serious', 'moderate', 'minor')),  -- 심각도
  CONSTRAINT `FK_scans_TO_issues_1` FOREIGN KEY (`scan_id`) REFERENCES `scans` (`scan_id`) ON DELETE CASCADE  -- scans 삭제 시 함께 삭제
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `issue_elements` (
  `element_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '요소 ID',
  `issue_id` BIGINT NOT NULL COMMENT '이슈 ID',
  `pin_no` INT NOT NULL COMMENT '오버레이 핀 번호(검사 내 요소 순번)',
  `css_selector` VARCHAR(500) NOT NULL COMMENT 'CSS 선택자(예: button.cta-secondary)',
  `html_snippet` TEXT NULL COMMENT '요소 HTML 일부(HTML 보기)',
  `bbox_x` INT NULL COMMENT '캡처 내 좌표 x(캡처 밖이면 bbox 전부 NULL)',
  `bbox_y` INT NULL COMMENT '캡처 내 좌표 y',
  `bbox_width` INT NULL COMMENT '너비(px)',
  `bbox_height` INT NULL COMMENT '높이(px)',
  PRIMARY KEY (`element_id`),
  CONSTRAINT `FK_issues_TO_issue_elements_1` FOREIGN KEY (`issue_id`) REFERENCES `issues` (`issue_id`) ON DELETE CASCADE  -- issues 삭제 시 함께 삭제
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `issue_suggestions` (
  `suggestion_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '제안 ID',
  `issue_id` BIGINT NOT NULL COMMENT '이슈 ID',
  `role` VARCHAR(20) NOT NULL COMMENT '대상 역할: designer | developer',
  `content` TEXT NOT NULL COMMENT '문제 설명·수정 방향',
  `code_snippet` TEXT NULL COMMENT '개발자에게 전달할 코드',
  `extra_data` JSON NULL COMMENT '추천 색상 등 구조화 데이터',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '생성일시',
  PRIMARY KEY (`suggestion_id`),
  CONSTRAINT `UQ_suggestion_role` UNIQUE (`issue_id`, `role`),  -- 이슈당 역할별 제안 1개
  CONSTRAINT `FK_issues_TO_issue_suggestions_1` FOREIGN KEY (`issue_id`) REFERENCES `issues` (`issue_id`) ON DELETE CASCADE  -- issues 삭제 시 함께 삭제
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `role_rules` (
  `category` VARCHAR(30) NOT NULL COMMENT 'issues.category 값',
  `work_role` VARCHAR(20) NOT NULL COMMENT '기본 담당 직무',
  PRIMARY KEY (`category`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `tasks` (
  `task_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '태스크 ID',
  `project_id` BIGINT NOT NULL COMMENT '프로젝트 ID',
  `source_issue_id` BIGINT NULL COMMENT '최초 생성 근거 이슈(수동 태스크면 NULL)',
  `issue_fingerprint` VARCHAR(64) NULL COMMENT '재검사 시 같은 문제를 같은 태스크에 이어 붙이는 키',
  `title` VARCHAR(255) NOT NULL COMMENT '할 일 제목',
  `description` TEXT NULL COMMENT '상세',
  `status` VARCHAR(20) NOT NULL DEFAULT 'todo' COMMENT 'todo | in_progress | in_review | done',
  `priority` VARCHAR(10) NOT NULL DEFAULT 'normal' COMMENT 'high | normal | low (이슈 severity에서 초기값)',
  `work_role` VARCHAR(20) NULL COMMENT '필요 직무(role_rules로 자동 설정)',
  `assignee_id` BIGINT NULL COMMENT '현재 담당자(이력은 task_assignments)',
  `created_by` BIGINT NULL COMMENT '생성자(자동 생성이면 NULL)',
  `due_date` DATE NULL COMMENT '마감일',
  `completed_at` DATETIME NULL COMMENT '완료일시',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '생성일시',
  `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '수정일시',
  PRIMARY KEY (`task_id`),
  CONSTRAINT `UQ_task_fingerprint` UNIQUE (`project_id`, `issue_fingerprint`),  -- 같은 문제로 할 일 중복 생성 방지
  CONSTRAINT `CK_task_status` CHECK (`status` IN ('todo', 'in_progress', 'in_review', 'done')),  -- 할 일 상태
  CONSTRAINT `CK_task_priority` CHECK (`priority` IN ('high', 'normal', 'low')),  -- 우선순위
  CONSTRAINT `FK_projects_TO_tasks_1` FOREIGN KEY (`project_id`) REFERENCES `projects` (`project_id`) ON DELETE CASCADE,  -- projects 삭제 시 함께 삭제
  CONSTRAINT `FK_issues_TO_tasks_1` FOREIGN KEY (`source_issue_id`) REFERENCES `issues` (`issue_id`) ON DELETE SET NULL,  -- issues 삭제 시 NULL
  CONSTRAINT `FK_users_TO_tasks_1` FOREIGN KEY (`assignee_id`) REFERENCES `users` (`user_id`) ON DELETE SET NULL,  -- users 삭제 시 NULL
  CONSTRAINT `FK_users_TO_tasks_2` FOREIGN KEY (`created_by`) REFERENCES `users` (`user_id`) ON DELETE SET NULL  -- users 삭제 시 NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `task_assignments` (
  `assignment_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '배정 이력 ID',
  `task_id` BIGINT NOT NULL COMMENT '태스크 ID',
  `from_user_id` BIGINT NULL COMMENT '이전 담당자(최초 배정이면 NULL)',
  `to_user_id` BIGINT NULL COMMENT '새 담당자(배정 해제면 NULL)',
  `method` VARCHAR(10) NOT NULL COMMENT 'auto | manual | transfer | swap',
  `assigned_by` BIGINT NULL COMMENT '실행자(auto면 NULL)',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '배정일시',
  PRIMARY KEY (`assignment_id`),
  CONSTRAINT `CK_asg_method` CHECK (`method` IN ('auto', 'manual', 'transfer', 'swap')),  -- 배정 방식
  CONSTRAINT `FK_tasks_TO_task_assignments_1` FOREIGN KEY (`task_id`) REFERENCES `tasks` (`task_id`) ON DELETE CASCADE,  -- tasks 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_task_assignments_1` FOREIGN KEY (`from_user_id`) REFERENCES `users` (`user_id`) ON DELETE SET NULL,  -- users 삭제 시 NULL
  CONSTRAINT `FK_users_TO_task_assignments_2` FOREIGN KEY (`to_user_id`) REFERENCES `users` (`user_id`) ON DELETE SET NULL,  -- users 삭제 시 NULL
  CONSTRAINT `FK_users_TO_task_assignments_3` FOREIGN KEY (`assigned_by`) REFERENCES `users` (`user_id`) ON DELETE SET NULL  -- users 삭제 시 NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `task_transfer_requests` (
  `request_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '요청 ID',
  `task_id` BIGINT NOT NULL COMMENT '넘기려는 내 태스크',
  `swap_task_id` BIGINT NULL COMMENT '교환이면 받아올 상대 태스크, 단순 이관이면 NULL',
  `requester_id` BIGINT NOT NULL COMMENT '요청자',
  `target_user_id` BIGINT NOT NULL COMMENT '받는 사람',
  `message` VARCHAR(500) NULL COMMENT '요청 사유',
  `status` VARCHAR(10) NOT NULL DEFAULT 'pending' COMMENT 'pending | accepted | rejected | cancelled',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '요청일시',
  `responded_at` DATETIME NULL COMMENT '응답일시',
  PRIMARY KEY (`request_id`),
  CONSTRAINT `CK_tr_status` CHECK (`status` IN ('pending', 'accepted', 'rejected', 'cancelled')),  -- 요청 상태
  CONSTRAINT `FK_tasks_TO_task_transfer_requests_1` FOREIGN KEY (`task_id`) REFERENCES `tasks` (`task_id`) ON DELETE CASCADE,  -- tasks 삭제 시 함께 삭제
  CONSTRAINT `FK_tasks_TO_task_transfer_requests_2` FOREIGN KEY (`swap_task_id`) REFERENCES `tasks` (`task_id`) ON DELETE CASCADE,  -- tasks 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_task_transfer_requests_1` FOREIGN KEY (`requester_id`) REFERENCES `users` (`user_id`),  -- users 참조 중이면 삭제 막음
  CONSTRAINT `FK_users_TO_task_transfer_requests_2` FOREIGN KEY (`target_user_id`) REFERENCES `users` (`user_id`)  -- users 참조 중이면 삭제 막음
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `comments` (
  `comment_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '코멘트 ID',
  `scan_id` BIGINT NOT NULL COMMENT '검사 ID(핀이 꽂힌 화면)',
  `issue_id` BIGINT NULL COMMENT '이슈 코멘트면 이슈 ID',
  `task_id` BIGINT NULL COMMENT '할 일 코멘트면 태스크 ID',
  `parent_comment_id` BIGINT NULL COMMENT '답글이면 원 코멘트 ID',
  `author_id` BIGINT NOT NULL COMMENT '작성자',
  `body` TEXT NOT NULL COMMENT '본문(@멘션 포함)',
  `pin_x` INT NULL COMMENT '자유 핀 x좌표(scans.viewport_width 기준 px)',
  `pin_y` INT NULL COMMENT '자유 핀 y좌표(scans.page_height 기준 px)',
  `resolved_by` BIGINT NULL COMMENT '스레드 해결 처리자',
  `resolved_at` DATETIME NULL COMMENT '스레드 해결일시',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '작성일시',
  PRIMARY KEY (`comment_id`),
  CONSTRAINT `FK_scans_TO_comments_1` FOREIGN KEY (`scan_id`) REFERENCES `scans` (`scan_id`) ON DELETE CASCADE,  -- scans 삭제 시 함께 삭제
  CONSTRAINT `FK_issues_TO_comments_1` FOREIGN KEY (`issue_id`) REFERENCES `issues` (`issue_id`) ON DELETE CASCADE,  -- issues 삭제 시 함께 삭제
  CONSTRAINT `FK_tasks_TO_comments_1` FOREIGN KEY (`task_id`) REFERENCES `tasks` (`task_id`) ON DELETE CASCADE,  -- tasks 삭제 시 함께 삭제
  CONSTRAINT `FK_comments_TO_comments_1` FOREIGN KEY (`parent_comment_id`) REFERENCES `comments` (`comment_id`) ON DELETE CASCADE,  -- comments 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_comments_1` FOREIGN KEY (`author_id`) REFERENCES `users` (`user_id`),  -- users 참조 중이면 삭제 막음
  CONSTRAINT `FK_users_TO_comments_2` FOREIGN KEY (`resolved_by`) REFERENCES `users` (`user_id`) ON DELETE SET NULL  -- users 삭제 시 NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `comment_mentions` (
  `comment_id` BIGINT NOT NULL COMMENT '코멘트 ID',
  `mentioned_user_id` BIGINT NOT NULL COMMENT '멘션된 사용자',
  PRIMARY KEY (`comment_id`, `mentioned_user_id`),
  CONSTRAINT `FK_comments_TO_comment_mentions_1` FOREIGN KEY (`comment_id`) REFERENCES `comments` (`comment_id`) ON DELETE CASCADE,  -- comments 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_comment_mentions_1` FOREIGN KEY (`mentioned_user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE  -- users 삭제 시 함께 삭제
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `notifications` (
  `notification_id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '알림 ID',
  `user_id` BIGINT NOT NULL COMMENT '받는 사람',
  `type` VARCHAR(20) NOT NULL COMMENT 'mention(comment_id) | resolved(task_id) | shared(scan_id) | assigned(task_id) | transfer_request(request_id)',
  `actor_id` BIGINT NULL COMMENT '알림을 발생시킨 사람',
  `comment_id` BIGINT NULL COMMENT '대상 코멘트',
  `scan_id` BIGINT NULL COMMENT '대상 검사',
  `task_id` BIGINT NULL COMMENT '대상 태스크',
  `request_id` BIGINT NULL COMMENT '대상 교환 요청',
  `is_read` BOOLEAN NOT NULL DEFAULT FALSE COMMENT '읽음 여부',
  `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '발생일시',
  PRIMARY KEY (`notification_id`),
  CONSTRAINT `CK_noti_type` CHECK (`type` IN ('mention', 'resolved', 'shared', 'assigned', 'transfer_request')),  -- 알림 종류
  CONSTRAINT `FK_users_TO_notifications_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE,  -- users 삭제 시 함께 삭제
  CONSTRAINT `FK_users_TO_notifications_2` FOREIGN KEY (`actor_id`) REFERENCES `users` (`user_id`) ON DELETE SET NULL,  -- users 삭제 시 NULL
  CONSTRAINT `FK_comments_TO_notifications_1` FOREIGN KEY (`comment_id`) REFERENCES `comments` (`comment_id`) ON DELETE CASCADE,  -- comments 삭제 시 함께 삭제
  CONSTRAINT `FK_scans_TO_notifications_1` FOREIGN KEY (`scan_id`) REFERENCES `scans` (`scan_id`) ON DELETE CASCADE,  -- scans 삭제 시 함께 삭제
  CONSTRAINT `FK_tasks_TO_notifications_1` FOREIGN KEY (`task_id`) REFERENCES `tasks` (`task_id`) ON DELETE CASCADE,  -- tasks 삭제 시 함께 삭제
  CONSTRAINT `FK_task_transfer_requests_TO_notifications_1` FOREIGN KEY (`request_id`) REFERENCES `task_transfer_requests` (`request_id`) ON DELETE CASCADE  -- task_transfer_requests 삭제 시 함께 삭제
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 자동 배정 규칙 시드 (이슈 카테고리 → 담당 직무)
INSERT INTO `role_rules` (`category`, `work_role`) VALUES
  ('color_contrast', 'designer'),   -- 색 대비 → 디자이너
  ('alt_text',       'developer'),  -- 대체 텍스트 → 개발자
  ('keyboard',       'developer'),  -- 키보드 접근 → 개발자
  ('form_label',     'developer'),  -- 폼 라벨 → 개발자
  ('other',          'pm');         -- 기타 → PM 분류
