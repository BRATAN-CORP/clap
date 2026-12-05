{ lib
, python3Packages
, fetchurl
, makeWrapper
}:

python3Packages.buildPythonApplication rec {
  pname = "clap-compiler";
  version = "0.104.0";
  pyproject = true;

  src = fetchurl {
    url = "https://github.com/BRATAN-CORP/clap/releases/download/v${version}/clap_compiler-${version}.tar.gz";
    hash = "sha256-5lSWBlDVXzRErkf6f0RfqrAaRfNMDmkILuCgww+2sCY=";
  };

  nativeBuildInputs = [
    python3Packages.setuptools
    python3Packages.wheel
    makeWrapper
  ];

  dontUseCmakeConfigure = true;
  # Python metadata pins pip helper wheels exactly; this distro package intentionally
  # uses compatible Nix-built CMake/Ninja executables instead.
  dontCheckRuntimeDeps = true;

  propagatedBuildInputs = [
    python3Packages.cmake
    python3Packages.ninja
  ];

  postInstall = ''
    wrapProgram $out/bin/clap \
      --prefix PATH : ${lib.makeBinPath [ python3Packages.cmake python3Packages.ninja ]}
  '';

  meta = with lib; {
    description = "Zero-setup C/C++ compiler frontend";
    homepage = "https://github.com/BRATAN-CORP/clap";
    license = licenses.mit;
    mainProgram = "clap";
    platforms = platforms.unix;
  };
}
