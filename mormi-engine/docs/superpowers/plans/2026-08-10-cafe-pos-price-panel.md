# Cafe POS Price Panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** 계산대 가격을 실제 포스기 화면 안의 정면형 패널에 완전히 수용한다.

**Architecture:** 배경 이미지는 유지하고 `.cafe-pos-price`의 좌표·폭·배경·타이포그래피만 조정한다.

**Tech Stack:** CSS, pytest, localhost browser verification

### Task 1: 가격 패널 경계 고정

- [ ] `tests/test_cafe.py`에 포스기 패널 폭·위치·nowrap·clamp 계약 테스트를 작성한다.
- [ ] 테스트가 기존 넓은 가격 영역 때문에 실패하는지 확인한다.
- [ ] `cafe/cafe-scenes.css`의 `.cafe-pos-price`만 최소 수정한다.
- [ ] 전체 pytest와 JavaScript 문법 검사를 실행한다.
- [ ] 모바일 브라우저에서 `7,100원`이 포스기 안에 있는지 확인한다.

