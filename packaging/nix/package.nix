{ lib
, python3Packages
, fetchurl
, cmake
, ninja
, makeWrapper
}:

python3Packages.buildPythonApplication rec {
  pname = "clap-compiler";
  version = "0.17.0";
  pyproject = true;

  src = fetchurl {
    url = "https://github.com/BRATAN-CORP/clap/releases/download/v${version}/clap_compiler-${version}.tar.gz";
    hash = "sha256-AdnhB9mWbGlbg1Wk03WSzGnC03XBKsFBFzlQgALLKGc=";
  };

  nativeBuildInputs = [
    python3Packages.setuptools
    python3Packages.wheel
    makeWrapper
  ];

  buildInputs = [
    cmake
    ninja
  ];

  postInstall = ''
    wrapProgram $out/bin/clap \
      --prefix PATH : ${lib.makeBinPath [ cmake ninja ]}
  '';

  meta = with lib; {
    description = "Zero-setup C/C++ compiler frontend";
    homepage = "https://github.com/BRATAN-CORP/clap";
    license = licenses.mit;
    mainProgram = "clap";
    platforms = platforms.unix;
  };
}
