"""백엔드: 최적화된 레코드 리스트를 받아 서로 다른 출력 형식을 만든다.

  usda.py : 합쳐진 단일 .usda 파일 (usdcat --flatten과 비교 가능)
  obj.py  : Wavefront .obj 3D 모델 (Blender 등 아무 3D 뷰어에서 열림)

컴파일러에서 x86 백엔드와 ARM 백엔드가 같은 IR을 받아 다른 기계어를 내는 것과 같은 구조.
"""
